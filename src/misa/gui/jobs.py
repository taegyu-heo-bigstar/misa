"""One in-process analysis per workstation. Only public job fields reach disk."""

import json
import logging
import shutil
import sqlite3
import time
from collections import OrderedDict, deque
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path
from threading import Event, RLock, Thread
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

import av
from pydantic import Field, field_validator, model_validator

from ..buffer import BoundedBuffer
from ..config import SegmentationConfig, SemanticConfig, Strict, VisionConfig, http_url, is_loopback_url, rtsp
from ..domain import Frame
from ..output import ImageOutputAdapter, MetadataOutputAdapter, SQLiteOutputAdapter
from ..processing import ByteTrackAdapter, PipelineEngine
from ..providers import UltralyticsMisa
from ..segmentation import YOLOSegMisa
from ..semantic import AsyncInferenceManager, RemoteMisa
from .video import LiveFrames, VideoWriter, jpeg_bytes, overlay, source

log = logging.getLogger(__name__)
FILES = {
    "mp4": "processed.mp4",
    "jsonl": "metadata.jsonl",
    "sqlite": "results.sqlite",
    "images": "images",
    "rtsp": None,
}
KEYS = {"openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY"}
ACTIVE = {"starting", "running", "reconnecting", "paused", "finishing"}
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
    semantic: Literal["openai", "gemini", "local"] | None = None
    semantic_base_url: str | None = Field(None, max_length=2048)
    consent: bool = False
    api_model: str = Field("gpt-4.1-mini", pattern=r"^[A-Za-z0-9._:/-]{1,100}$")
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
        if self.semantic == "local":
            http_url(self.semantic_base_url or "")
            if not is_loopback_url(self.semantic_base_url) and not self.consent:
                raise ValueError("consent required")
        elif self.semantic and not self.consent:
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
    tracker = ByteTrackAdapter(settings.buffer) if settings.tracking else None
    segmenter = None
    if settings.segment:
        segmenter = YOLOSegMisa(
            SegmentationConfig(
                enabled=True,
                device=settings.device,
                model=weights(settings.seg_model),
                confidence=settings.confidence,
                image_size=settings.size,
            )
        )
        provider = segmenter
    else:
        vision = VisionConfig(
            device=settings.device,
            model=weights(settings.model),
            confidence=settings.confidence,
            tracking=settings.tracking,
            image_size=settings.size,
            track_buffer=settings.buffer,
        )
        provider = UltralyticsMisa(vision)
    semantic = None
    if settings.semantic:
        config = SemanticConfig(
            enabled=True,
            allow_external=settings.consent,
            provider=settings.semantic,
            base_url=settings.semantic_base_url if settings.semantic == "local" else None,
            key_env=KEYS.get(settings.semantic, "LOCAL_VLM_API_KEY"),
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
    def __init__(self, key, folder, settings, fps, *, async_mode=False):
        self.key = key
        self.async_mode = async_mode
        name = FILES[key]
        self.final = folder / name if name else None
        self.tmp = folder / (name + ".part") if name else None
        self.state = {"status": "waiting", "count": 0}
        self._lock = RLock()
        self._queue = None
        self._thread = None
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
        if async_mode:
            self._queue = BoundedBuffer(2)
            self._thread = Thread(target=self._run, daemon=True, name=f"misa-sink-{key}")
            self._thread.start()

    def _run(self):
        while True:
            item = self._queue.pop()
            if item is None:
                break
            self._write_sync(*item)

    def _write_sync(self, result, image, duration):
        with self._lock:
            if self.state["status"] == "failed":
                return
        try:
            if self.key in ("mp4", "rtsp"):
                self.writer.publish(image, result.frame.pts_ns, duration)
            else:
                self.writer.publish(result)
            with self._lock:
                self.state["status"] = "writing"
                self.state["count"] += 1
        except Exception as exc:  # noqa: BLE001 - isolate adapters and redact credentials
            log.warning("Writing %s failed (%s)", self.key, type(exc).__name__)
            with self._lock:
                self.state["status"] = "failed"
                self.state["error"] = (
                    "송출 주소와 서버 연결을 확인하세요."
                    if self.key == "rtsp"
                    else "출력 기록 실패 · 저장 공간과 형식을 확인하세요."
                )
            if self._queue is not None:
                self._queue.close(discard=True)

    def write(self, result, image, duration):
        with self._lock:
            if self.state["status"] == "failed":
                return
        if self._queue is not None:
            self._queue.push((result, image, duration))
        else:
            self._write_sync(result, image, duration)

    def snapshot_state(self):
        with self._lock:
            state = self.state.copy()
        if self._queue is not None:
            state["dropped"] = self._queue.dropped
        return state

    def finish(self):
        try:
            if self._queue is not None:
                self._queue.close()
            if self._thread is not None:
                self._thread.join(timeout=10)
                if self._thread.is_alive():
                    with self._lock:
                        self.state.update(status="failed", error="출력 종료 제한 시간을 초과했습니다.")
                    return
            self.writer.close()
            with self._lock:
                if self.state["status"] == "failed":
                    return
                count = self.state["count"]
            if not count:
                raise ValueError("empty output")
            if self.key == "mp4":
                with av.open(str(self.tmp)) as check:
                    if check.streams.video[0].frames != count:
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
            with self._lock:
                self.state["status"] = "done"
        except Exception as exc:  # noqa: BLE001 - isolate adapters and redact credentials
            log.warning("Closing %s failed (%s)", self.key, type(exc).__name__)
            with self._lock:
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
        self._preview_cache = OrderedDict()
        self._live = None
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
            "reconnects": 0,
            "position": 0,
            "fps": 0,
            "p95": None,
            "error": "",
            "outputs": {k: {"status": "waiting"} for k in settings.outputs},
            "settings": settings.model_dump(
                exclude={"token", "destination", "consent", "semantic", "semantic_base_url"}
            ),
        }
        atomic_write(self.folder, self.data)

    def preview_image(self, kind, frame_id=""):
        with self.lock:
            if frame_id:
                entry = self._preview_cache.get(frame_id)
                return entry.get(kind) if entry else None
            if self._preview_cache:
                latest = next(reversed(self._preview_cache.values()))
                return latest.get(kind)
            return None

    def snapshot(self, after=None):
        with self.lock:
            data = self.data.copy()
            live = self._live
            if live is not None:
                data["reconnects"] = getattr(live, "reconnects", 0)
                if getattr(live, "reconnecting", False) and data["state"] in ("starting", "running"):
                    data["state"] = "reconnecting"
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
        return {k: s.snapshot_state() for k, s in self.sinks.items()}

    def process(self, engine):
        live = None if self.local else LiveFrames(self.source, self.stop)
        self._live = live
        context = source(self.source) if self.local else nullcontext((None, iter(live)))
        try:
            with context as (_, frames):
                start = time.monotonic()
                first = None
                last_preview = last_save = 0
                last_reconnects = 0
                i = 0
                p95 = None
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
                        cur_reconnects = getattr(live, "reconnects", 0)
                        if cur_reconnects > last_reconnects:
                            last_reconnects = cur_reconnects
                            if engine.tracker is not None:
                                engine.tracker.reset()
                    if first is None:
                        first = timestamp
                        start = time.monotonic()
                    pts = timestamp - first
                    duration = round(raw.duration * raw.time_base * 1e9) if raw.duration else round(1e9 / fps)
                    if (
                        self.local
                        and "rtsp" in self.sinks
                        and self.sinks["rtsp"].snapshot_state()["status"] != "failed"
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
                    refresh_preview = now - last_preview >= 0.18 or i == self.data["info"]["count"] or p95 is None
                    if refresh_preview:
                        meta = json.loads(json.dumps(result.metadata(), default=str))
                        fid = meta["frame_id"]
                        images = {"original": jpeg_bytes(frame.data), "processed": jpeg_bytes(image)}
                        meta.update(
                            original=f"/api/preview/{self.uid.hex}/original.jpg?f={fid}",
                            processed=f"/api/preview/{self.uid.hex}/processed.jpg?f={fid}",
                        )
                        p95 = round(sorted(self.samples)[int((len(self.samples) - 1) * 0.95)], 1)
                        with self.lock:
                            self._preview_cache[fid] = images
                            while len(self._preview_cache) > 16:
                                self._preview_cache.popitem(last=False)
                            self.preview = meta
                        last_preview = now
                    outputs = self.output_states()
                    stats = {
                        "frames": i,
                        "position": (pts + duration) / 1e9,
                        "fps": round(i / max(0.001, now - start), 1),
                        "dropped": live.queue.dropped if live else 0,
                        "reconnects": getattr(live, "reconnects", 0) if live else 0,
                        "p95": p95,
                        "outputs": outputs,
                        "segmentation_errors": engine.segmentation_errors,
                        "semantic_errors": engine.semantic.errors if engine.semantic else 0,
                    }
                    with self.lock:
                        self.update(state="finishing" if self.stop.is_set() else "running", **stats)
                    if all(s["status"] == "failed" for s in outputs.values()):
                        raise OSError("all outputs failed")
                    if now - last_save > 3:
                        if shutil.disk_usage(self.folder).free < RESERVE:
                            raise BufferError("low storage")
                        self.persist()
                        last_save = now
        finally:
            if live is not None:
                self.update(reconnects=getattr(live, "reconnects", 0))
            self._live = None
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
                self.sinks[key] = Sink(
                    key, self.folder, self.settings, self.data["info"]["fps"], async_mode=not self.local
                )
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
                or (self.local and self.data["dropped"])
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
