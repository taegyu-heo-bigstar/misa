"""Optional bounded asynchronous whole-frame semantic analysis."""
from concurrent.futures import ThreadPoolExecutor, Future
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from uuid import uuid4
import base64
import logging
import os
import time

from .domain import ShinigamiEye

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class AnalysisResult:
    request_id: str
    session_id: str
    frame_id: str
    sequence_number: int
    eye: ShinigamiEye
    completed_at: str
    text: str


class SemanticMisa:
    """Function-specific semantic provider port."""
    def initialize(self):
        pass

    def analyze(self, image):
        raise NotImplementedError

    def shutdown(self):
        pass


class RemoteMisa(SemanticMisa):
    def __init__(self, config):
        self.config = config
        self.eye = ShinigamiEye(config.model, config.provider, "semantic")
        self.client = None

    def initialize(self):
        import httpx
        key = os.environ.get(self.config.key_env)
        if self.config.provider == "local":
            if not self.config.base_url:
                raise RuntimeError("local semantic base_url missing")
            headers = {"Authorization": "Bearer " + key} if key else {}
            self.client = httpx.Client(
                headers=headers, timeout=self.config.timeout_seconds, trust_env=False
            )
            return
        if not key:
            raise RuntimeError("semantic API credential missing")
        if self.config.provider == "openai":
            headers = {"Authorization": "Bearer " + key}
        else:
            headers = {"x-goog-api-key": key}
        self.client = httpx.Client(headers=headers, timeout=self.config.timeout_seconds)

    def analyze(self, image):
        import cv2
        ok, encoded = cv2.imencode(".jpg", image)
        if not ok:
            raise RuntimeError("JPEG encoding failed")
        data = base64.b64encode(encoded.tobytes()).decode("ascii")
        if self.config.provider == "local":
            endpoint = self.config.base_url.rstrip("/") + "/chat/completions"
            response = self.client.post(endpoint, json={
                "model": self.config.model,
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": self.config.prompt},
                    {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + data}},
                ]}],
                "max_tokens": 512,
            })
            response.raise_for_status()
            parts = []
            for choice in response.json().get("choices", []):
                content = choice.get("message", {}).get("content")
                if isinstance(content, str) and content.strip():
                    parts.append(content)
                elif isinstance(content, list):
                    parts.extend(
                        item["text"] for item in content
                        if isinstance(item, dict) and item.get("type") == "text" and item.get("text")
                    )
        elif self.config.provider == "openai":
            endpoint = (
                self.config.base_url.rstrip("/") + "/responses"
                if self.config.base_url
                else "https://api.openai.com/v1/responses"
            )
            response = self.client.post(endpoint, json={
                "model": self.config.model,
                "input": [{"role": "user", "content": [
                    {"type": "input_text", "text": self.config.prompt},
                    {"type": "input_image", "image_url": "data:image/jpeg;base64," + data}
                ]}],
                "max_output_tokens": 512, "store": False,
            })
            response.raise_for_status()
            parts = [c["text"] for item in response.json().get("output", [])
                     for c in item.get("content", []) if c.get("type") == "output_text"]
        else:
            response = self.client.post(
                "https://generativelanguage.googleapis.com/v1beta/models/" +
                self.config.model + ":generateContent", json={
                    "contents": [{"parts": [{"text": self.config.prompt},
                        {"inline_data": {"mime_type": "image/jpeg", "data": data}}]}],
                    "generationConfig": {"maxOutputTokens": 512}
                })
            response.raise_for_status()
            parts = [p["text"] for candidate in response.json().get("candidates", [])
                     for p in candidate.get("content", {}).get("parts", []) if "text" in p]
        if not parts:
            raise RuntimeError("no semantic response")
        return "\n".join(parts)

    def shutdown(self):
        if self.client is not None:
            self.client.close()
            self.client = None


class AsyncInferenceManager:
    """Single worker, bounded pending work; never waits in the video path."""
    def __init__(self, provider, interval_seconds=5, ttl_seconds=15, capacity=1):
        self.provider = provider
        self.interval = interval_seconds
        self.ttl = ttl_seconds
        self.capacity = capacity
        self.executor = None
        self.pending: dict[Future, float] = {}
        self.latest = None
        self.last_submit = float("-inf")
        self.session = None
        self.errors = 0
        self.skipped = 0

    def initialize(self):
        self.provider.initialize()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="semantic")

    def _execute(self, frame, deadline, request_id):
        if time.monotonic() > deadline:
            return None
        text = self.provider.analyze(frame.data)
        return AnalysisResult(request_id, str(frame.session_id), str(frame.frame_id),
                              frame.sequence_number, self.provider.eye,
                              datetime.now(timezone.utc).isoformat(), text)

    def process(self, result):
        now = time.monotonic()
        frame = result.frame
        if self.session != frame.session_id:
            self.session = frame.session_id
            self.latest = None
            self.last_submit = float("-inf")
            for future in self.pending:
                future.cancel()
        for future, deadline in list(self.pending.items()):
            if not future.done():
                continue
            del self.pending[future]
            try:
                value = future.result()
                if (value is not None and now <= deadline
                        and value.session_id == str(frame.session_id)):
                    self.latest = (value, deadline)
            except Exception as exc:
                self.errors += 1
                log.warning("semantic inference failed (%s)", type(exc).__name__)
        if now - self.last_submit >= self.interval:
            self.last_submit = now
            if len(self.pending) < self.capacity:
                deadline = now + self.ttl
                future = self.executor.submit(self._execute, frame, deadline, str(uuid4()))
                self.pending[future] = deadline
            else:
                self.skipped += 1
        if self.latest and now <= self.latest[1]:
            result.analyses = [asdict(self.latest[0])]
        else:
            self.latest = None

    def shutdown(self):
        if self.executor is not None:
            self.executor.shutdown(wait=True, cancel_futures=True)
            self.executor = None
        self.provider.shutdown()
