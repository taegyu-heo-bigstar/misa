"""Independently buffered output workers and JSON Lines metadata."""
from pathlib import Path
import json
import logging
from threading import Thread
from .buffer import BoundedBuffer

log = logging.getLogger(__name__)


class MetadataOutputAdapter:
    def __init__(self, path):
        self.path = Path(path)
        self.file = None

    def publish(self, result):
        if self.file is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.file = self.path.open("a", encoding="utf-8")
        self.file.write(json.dumps(result.metadata(), default=str, allow_nan=False) + "\n")
        self.file.flush()

    def close(self):
        if self.file is not None:
            self.file.close()
            self.file = None


class OutputWorker:
    def __init__(self, adapter, capacity):
        self.adapter = adapter
        self.queue = BoundedBuffer(capacity)
        self.errors = 0
        self.failed = False
        self.thread = Thread(target=self._run, daemon=True, name=type(adapter).__name__)

    def start(self):
        self.thread.start()

    def _run(self):
        try:
            while True:
                item = self.queue.pop()
                if item is None:
                    break
                try:
                    self.adapter.publish(item)
                except Exception as exc:
                    self.errors += 1
                    self.failed = True
                    log.error("output disabled: %s (%s)", type(self.adapter).__name__, type(exc).__name__)
                    self.queue.close(discard=True)
                    break
        finally:
            try:
                self.adapter.close()
            except Exception:
                self.errors += 1
                self.failed = True

    def stop(self, timeout=5):
        self.queue.close()
        self.thread.join(timeout)
        if self.thread.is_alive():
            self.failed = True
            log.error("output shutdown deadline exceeded")


class OutputRouter:
    def __init__(self, adapters, capacity=2):
        self.workers = [OutputWorker(adapter, capacity) for adapter in adapters]

    def start(self):
        for worker in self.workers:
            worker.start()

    def publish(self, result):
        for worker in self.workers:
            worker.queue.push(result)

    def status(self):
        return [{"adapter": type(w.adapter).__name__, "errors": w.errors,
                 "failed": w.failed, "dropped": w.queue.dropped,
                 "queued": len(w.queue)} for w in self.workers]

    def shutdown(self):
        for worker in self.workers:
            worker.stop()


class ImageOutputAdapter:
    """Optional sampled raw frames and detected-object crops; local files only."""
    def __init__(self, directory, interval_seconds, *, kinds=("frame", "crop", "mask"), media_time=False):
        self.kinds = kinds
        self.media_time = media_time
        self.directory = Path(directory)
        self.interval = interval_seconds
        self.last = float("-inf")

    def publish(self, result):
        import time
        import cv2
        import numpy as np
        now = result.frame.pts_ns / 1e9 if self.media_time else time.monotonic()
        if now - self.last < self.interval:
            return
        self.last = now
        folder = self.directory / str(result.frame.session_id) / str(result.frame.frame_id)
        folder.mkdir(parents=True, exist_ok=True)
        image = result.frame.data
        if "frame" in self.kinds and not cv2.imwrite(str(folder / "frame.jpg"), image):
            raise OSError("frame image write failed")
        h, w = image.shape[:2]
        for detection in (result.detections if "crop" in self.kinds else []):
            x1, y1, x2, y2 = map(int, detection.box)
            x1, x2 = max(0,x1), min(w,x2)
            y1, y2 = max(0,y1), min(h,y2)
            if x2 > x1 and y2 > y1:
                if not cv2.imwrite(str(folder / (str(detection.detection_id) + ".jpg")),
                                   image[y1:y2, x1:x2]):
                    raise OSError("crop image write failed")
        for idx, segmentation in enumerate(result.segmentations if "mask" in self.kinds else []):
            points = np.asarray(segmentation["polygon"], dtype=np.int32)
            if len(points) < 3:
                continue
            points = points.copy()
            points[:, 0] = np.clip(points[:, 0], 0, w - 1)
            points[:, 1] = np.clip(points[:, 1], 0, h - 1)
            x1, y1 = int(points[:, 0].min()), int(points[:, 1].min())
            x2, y2 = int(points[:, 0].max()) + 1, int(points[:, 1].max()) + 1
            if x2 <= x1 or y2 <= y1:
                continue
            shifted = points - np.array([x1, y1], dtype=np.int32)
            mask = np.zeros((y2 - y1, x2 - x1), dtype=np.uint8)
            cv2.fillPoly(mask, [shifted], 255)
            bgra = cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_BGR2BGRA)
            bgra[:, :, 3] = mask
            if not cv2.imwrite(str(folder / f"mask-{idx}.png"), bgra):
                raise OSError("mask image write failed")

    def close(self):
        pass


class SQLiteOutputAdapter:
    """Optional frame-result snapshot and indexed detection store with batched commits."""
    def __init__(self, path, *, batch_size=30, flush_interval=0.5):
        self.path = Path(path)
        self.batch_size = max(1, int(batch_size))
        self.flush_interval = float(flush_interval)
        self.connection = None
        self._pending = 0
        self._last_flush = 0.0

    def _open(self):
        import sqlite3
        import time
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA synchronous=NORMAL")
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS frame_result ("
            "frame_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, "
            "sequence_number INTEGER NOT NULL, payload TEXT NOT NULL, "
            "UNIQUE(session_id, sequence_number))"
        )
        self.connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_frame_result_session_seq "
            "ON frame_result(session_id, sequence_number)"
        )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS detection_event ("
            "detection_id TEXT PRIMARY KEY, frame_id TEXT NOT NULL, "
            "session_id TEXT NOT NULL, sequence_number INTEGER NOT NULL, "
            "pts_ns INTEGER, class_id INTEGER NOT NULL, class_name TEXT NOT NULL, "
            "confidence REAL NOT NULL, local_track_id INTEGER, "
            "x1 REAL NOT NULL, y1 REAL NOT NULL, x2 REAL NOT NULL, y2 REAL NOT NULL)"
        )
        self.connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_detection_event_session_class "
            "ON detection_event(session_id, class_name)"
        )
        self.connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_detection_event_session_track "
            "ON detection_event(session_id, local_track_id)"
        )
        self.connection.commit()
        self._last_flush = time.monotonic()

    def publish(self, result):
        import time
        if self.connection is None:
            self._open()
        frame = result.frame
        frame_id = str(frame.frame_id)
        session_id = str(frame.session_id)
        self.connection.execute(
            "INSERT OR REPLACE INTO frame_result VALUES (?, ?, ?, ?)",
            (frame_id, session_id, frame.sequence_number,
             json.dumps(result.metadata(), default=str, allow_nan=False)),
        )
        if result.detections:
            tracks = {t.detection_id: t.local_track_id for t in result.tracks if t.detection_id is not None}
            rows = [
                (
                    str(d.detection_id),
                    frame_id,
                    session_id,
                    frame.sequence_number,
                    frame.pts_ns,
                    d.class_id,
                    d.class_name,
                    d.confidence,
                    tracks.get(d.detection_id),
                    d.box[0],
                    d.box[1],
                    d.box[2],
                    d.box[3],
                )
                for d in result.detections
            ]
            self.connection.executemany(
                "INSERT OR REPLACE INTO detection_event VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
        self._pending += 1
        now = time.monotonic()
        if self._pending >= self.batch_size or now - self._last_flush >= self.flush_interval:
            self.connection.commit()
            self._pending = 0
            self._last_flush = now

    def close(self):
        if self.connection is not None:
            try:
                if self._pending:
                    self.connection.commit()
                    self._pending = 0
            finally:
                self.connection.close()
                self.connection = None
