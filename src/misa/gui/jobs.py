"""One in-process analysis per workstation. Only public job fields reach disk."""

import json
import logging
import shutil
import sqlite3
import time
from collections import deque
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path
from threading import Event, RLock, Thread
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

import av
from pydantic import Field, field_validator, model_validator

from ..config import SegmentationConfig, SemanticConfig, Strict, VisionConfig, rtsp
from ..domain import Frame
from ..output import ImageOutputAdapter, MetadataOutputAdapter, SQLiteOutputAdapter
from ..processing import ByteTrackAdapter, PipelineEngine
from ..providers import UltralyticsMisa
from ..segmentation import YOLOSegMisa
from ..semantic import AsyncInferenceManager, RemoteMisa
from .video import LiveFrames, VideoWriter, jpeg, overlay, source

log = logging.getLogger(__name__)
FILES = {
    "mp4": "processed.mp4",
    "jsonl": "metadata.jsonl",
    "sqlite": "results.sqlite",
    "images": "images",
    "rtsp": None,
}
KEYS = {"openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY"}
ACTIVE = {"starting", "running", "paused", "finishing"}
RESERVE = 16 * 1024 * 1024


def endpoint(uri):
    parts = urlsplit(rtsp(uri))
    if not parts.path.strip("/") or any(c.isspace() for c in uri) or parts.fragment:
        raise ValueError("invalid stream")
    return parts.hostname, parts.port or (322 if parts.scheme == "rtsps" else 554), parts.path


class Options(Strict):
    token: str = Field(pattern=r"^[a-f0-9]{32}$")
    name: str = Field(pattern=r"^[가-힣A-Za-z0-9_-][가-힣A-Za-z0-9_. -]{0,63}$")
    model: Literal["yolo26n.pt", "yolo26s.pt", "yolo11n.pt"] = "yolo26n.pt"
    device: Literal["cpu", "cuda:0", "mps"] = "cpu"
    size: Literal[320, 640, 960, 1280] = 640
    confidence: float = Field(0.15, ge=0, le=1)
    tracking: bool = True
    buffer: int = Field(30, ge=1, le=300)
    segment: bool = False
    seg_model: Literal["yolo26n-seg.pt", "yolo11n-seg.pt"] = "yolo26n-seg.pt"
    semantic: Literal["openai", "gemini"] | None = None
    consent: bool = False
    api_model: str = Field("gpt-4.1-mini", pattern=r"^[A-Za-z0-9._-]{1,100}$")
    seconds: int = Field(5, ge=1, le=3600)
    outputs: list[Literal["mp4", "jsonl", "sqlite", "images", "rtsp"]] = Field(min_length=1, max_length=5)
    layers: list[Literal["box", "label", "score", "track", "mask"]] = Field(
        default_factory=lambda: ["box", "label", "score", "track", "mask"], max_length=5
    )
    images: list[Literal["frame", "crop", "mask"]] = Field(
        default_factory=lambda: ["frame", "crop"], max_length=3
    )
    interval: float = Field(5, ge=0.1, le=86400)
    destination: str | None = Field(None, max_length=2048)
    fps: int = Field(15, ge=1, le=120)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value):
        if ".." in value:
            raise ValueError("invalid name")
        return value.strip()

    @model_validator(mode="after")
    def check(self):
        if self.semantic and not self.consent:
            raise ValueError("consent required")
        if "images" in self.outputs and (not self.images or ("mask" in self.images and not self.segment)):
            raise ValueError("check image formats")
        if "rtsp" in self.outputs:
            endpoint(self.destination or "")
        if len(set(self.outputs)) != len(self.outputs):
            raise ValueError("duplicate output")
        return self


def weights(name):
    path = Path("models") / name
    return str(path) if path.is_file() else name


def build_engine(settings):
    vision = VisionConfig(
        device=settings.device,
        model=weights(settings.model),
        confidence=settings.confidence,
        tracking=settings.tracking,
        image_size=settings.size,
        track_buffer=settings.buffer,
    )
    provider = UltralyticsMisa(vision)
    tracker = ByteTrackAdapter(settings.buffer) if settings.tracking else None
    segmenter = None
    if settings.segment:
        segmenter = YOLOSegMisa(
            SegmentationConfig(enabled=True, device=settings.device, model=weights(settings.seg_model))
        )
    semantic = None
    if settings.semantic:
        config = SemanticConfig(
            enabled=True,
            allow_external=settings.consent,
            provider=settings.semantic,
            key_env=KEYS[settings.semantic],
            interval_seconds=settings.seconds,
            model=settings.api_model,
        )
        semantic = AsyncInferenceManager(RemoteMisa(config), settings.seconds, config.ttl_seconds)
    return PipelineEngine(provider, tracker, segmenter, semantic)


def atomic_write(folder, data):
    tmp = folder / ".session.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
    tmp.replace(folder / "session.json")


class Sink:
    def __init__(self, key, folder, settings, fps):
        self.key = key
        name = FILES[key]
        self.final = folder / name if name else None
        self.tmp = folder / (name + ".part") if name else None
        self.state = {"status": "waiting", "count": 0}
        if key == "mp4":
            self.writer = VideoWriter(self.tmp, fps)
        elif key == "rtsp":
            self.writer = VideoWriter(settings.destination, settings.fps)
        elif key == "images":
            self.writer = ImageOutputAdapter(
                self.tmp, settings.interval, kinds=settings.images, media_time=True
            )
        elif key == "jsonl":
            self.writer = MetadataOutputAdapter(self.tmp)
        elif key == "sqlite":
            self.writer = SQLiteOutputAdapter(self.tmp)

    def write(self, result, image, duration):
        if self.state["status"] == "failed":
            return
        try:
            if self.key in ("mp4", "rtsp"):
                self.writer.publish(image, result.frame.pts_ns, duration)
            else:
                self.writer.publish(result)
            self.state["status"] = "writing"
            self.state["count"] += 1
        except Exception as exc:  # noqa: BLE001 - isolate adapters and redact credentials
            log.warning("Writing %s failed (%s)", self.key, type(exc).__name__)
            self.state["status"] = "failed"
            self.state["error"] = (
                "송출 주소와 서버 연결을 확인하세요."
                if self.key == "rtsp"
                else "출력 기록 실패 · 저장 공간과 형식을 확인하세요."
            )

    def finish(self):
        try:
            self.writer.close()
            if self.state["status"] == "failed":
                return
            if not self.state["count"]:
                raise ValueError("empty output")
            if self.key == "mp4":
                with av.open(str(self.tmp)) as check:
                    if check.streams.video[0].frames != self.state["count"]:
                        raise ValueError("incomplete video")
                    next(check.decode(video=0))
            elif self.key == "sqlite":
                db = sqlite3.connect(self.tmp)
                try:
                    if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                        raise ValueError("database")
                finally:
                    db.close()
            if self.final:
                self.tmp.rename(self.final)
            self.state["status"] = "done"
        except Exception as exc:  # noqa: BLE001 - isolate adapters and redact credentials
            log.warning("Closing %s failed (%s)", self.key, type(exc).__name__)
            self.state.update(status="failed", error="마무리 실패 · 저장 공간과 출력 상태를 확인하세요.")


class Job:
    def __init__(self, root, source_value, info, settings, factory=build_engine):
        self.uid = uuid4()
        self.folder = root / (settings.name + "_" + self.uid.hex[:12])
        self.folder.mkdir(mode=0o700)
        self.source, self.settings, self.factory = source_value, settings, factory
        self.local = isinstance(source_value, Path)
        self.stop, self.pause = Event(), Event()
        self.lock = RLock()
        self.thread = Thread(target=self.run, name="misa-analysis")
        self.samples = deque(maxlen=1024)
        self.sinks = {}
        self.preview = None
        self.data = {
            "id": self.uid.hex,
            "name": settings.name,
            "folder": self.folder.name,
            "created": datetime.now(UTC).isoformat(),
            "local": self.local,
            "info": info,
            "state": "starting",
            "frames": 0,
            "dropped": 0,
            "position": 0,
            "fps": 0,
            "p95": None,
            "error": "",
            "outputs": {k: {"status": "waiting"} for k in settings.outputs},
            "settings": settings.model_dump(exclude={"token", "destination", "consent", "semantic"}),
        }
        atomic_write(self.folder, self.data)

    def snapshot(self, after=None):
        with self.lock:
            data = self.data.copy()
            if self.preview and after != self.preview["frame_id"]:
                data["preview"] = self.preview
            return data

    def update(self, **fields):
        with self.lock:
            self.data.update(fields)

    def control(self, action):
        with self.lock:
            if self.data["state"] not in ACTIVE or self.data["state"] == "finishing":
                raise ValueError
            if action == "stop":
                self.stop.set()
                self.data["state"] = "finishing"
            elif self.local and action in ("pause", "resume"):
                if action == "pause":
                    self.pause.set()
                else:
                    self.pause.clear()
            else:
                raise ValueError

    def output_states(self):
        return {k: s.state.copy() for k, s in self.sinks.items()}

    def process(self, engine):
        live = None if self.local else LiveFrames(self.source, self.stop)
        context = source(self.source) if self.local else nullcontext((None, iter(live)))
        with context as (_, frames):
            start = time.monotonic()
            first = None
            last_preview = last_save = 0
            i = 0
            fps = self.data["info"]["fps"]
            while not self.stop.is_set():
                if self.pause.is_set():
                    self.update(state="paused")
                    held = time.monotonic()
                    while self.pause.is_set() and not self.stop.wait(0.08):
                        pass
                    start += time.monotonic() - held
                    if self.stop.is_set():
                        break
                try:
                    item = next(frames)
                except StopIteration:
                    if self.stop.is_set():
                        break
                    if (
                        self.local
                        and i
                        and (not self.data["info"]["count"] or i == self.data["info"]["count"])
                    ):
                        return True
                    raise ValueError("unexpected end")
                if self.local:
                    raw = item
                    timestamp = round(raw.pts * raw.time_base * 1_000_000_000)
                else:
                    raw, timestamp = item
                if first is None:
                    first = timestamp
                    start = time.monotonic()
                pts = timestamp - first
                duration = round(raw.duration * raw.time_base * 1e9) if raw.duration else round(1e9 / fps)
                if (
                    self.local
                    and "rtsp" in self.sinks
                    and self.sinks["rtsp"].state["status"] != "failed"
                    and self.stop.wait(max(0, start + pts / 1e9 - time.monotonic()))
                ):
                    break
                frame = Frame(self.uid, i, raw.to_ndarray(format="bgr24"), pts)
                result = engine.execute(frame)
                image = overlay(result, self.settings.layers)
                self.samples.append((time.monotonic() - frame.received_monotonic) * 1000)
                for sink in self.sinks.values():
                    sink.write(result, image, duration)
                now = time.monotonic()
                i += 1
                if now - last_preview >= 0.18 or i == self.data["info"]["count"]:
                    meta = json.loads(json.dumps(result.metadata(), default=str))
                    meta.update(original=jpeg(frame.data), processed=jpeg(image))
                    with self.lock:
                        self.preview = meta
                    last_preview = now
                stats = {
                    "frames": i,
                    "position": (pts + duration) / 1e9,
                    "fps": round(i / max(0.001, now - start), 1),
                    "dropped": live.queue.dropped if live else 0,
                    "p95": round(sorted(self.samples)[int((len(self.samples) - 1) * 0.95)], 1),
                    "outputs": self.output_states(),
                    "segmentation_errors": engine.segmentation_errors,
                    "semantic_errors": engine.semantic.errors if engine.semantic else 0,
                }
                with self.lock:
                    self.update(state="finishing" if self.stop.is_set() else "running", **stats)
                if all(s.state["status"] == "failed" for s in self.sinks.values()):
                    raise OSError("all outputs failed")
                if now - last_save > 3:
                    if shutil.disk_usage(self.folder).free < RESERVE:
                        raise BufferError("low storage")
                    self.persist()
                    last_save = now
        return False

    def persist(self):
        try:
            atomic_write(self.folder, self.data)
        except OSError:
            self.update(storage_warning=True)

    def run(self):
        complete = False
        engine = None
        error = ""
        stage = "모델을 준비하지 못했습니다. 가중치와 설치 환경을 확인하세요."
        try:
            engine = self.factory(self.settings)
            engine.initialize()
            stage = "영상 처리 실패 · 입력 파일, 코덱 또는 모델을 확인하세요."
            for key in self.settings.outputs:
                self.sinks[key] = Sink(key, self.folder, self.settings, self.data["info"]["fps"])
            complete = self.process(engine)
        except BufferError:
            error = "저장 공간 부족으로 중단했습니다. 공간을 확보한 뒤 새 분석을 시작하세요."
        except ConnectionError:
            error = "스트림 연결이 끊겼습니다. 입력을 다시 검사하세요."
        except Exception as exc:  # noqa: BLE001 - isolate adapters and redact credentials
            log.error("Analysis failed (%s)", type(exc).__name__)
            error = stage
        finally:
            self.update(state="finishing")
            for sink in self.sinks.values():
                sink.finish()
            if engine is not None:
                try:
                    engine.shutdown()
                except Exception as exc:  # noqa: BLE001 - isolate adapters and redact credentials
                    log.warning("Worker shutdown failed (%s)", type(exc).__name__)
                    error = error or "분석 엔진 종료 오류"
            if self.local:
                try:
                    self.source.unlink(missing_ok=True)
                except OSError:
                    error = error or "임시 입력 정리 실패"
            self.source = None
            self.settings.destination = None
            outputs = self.output_states()
            success = sum(x["status"] == "done" for x in outputs.values())
            if not success:
                state = "failed"
                error = error or "저장되거나 송출된 결과가 없습니다."
            elif (
                success < len(outputs)
                or self.data["dropped"]
                or self.data.get("segmentation_errors")
                or self.data.get("semantic_errors")
            ):
                state = "partial"
            elif error or (self.local and not complete):
                state = "stopped"
            else:
                state = "done"
            with self.lock:
                self.update(
                    state=state,
                    error=error,
                    outputs=outputs,
                    interrupted=bool(error or (self.local and not complete)),
                )
                self.persist()
