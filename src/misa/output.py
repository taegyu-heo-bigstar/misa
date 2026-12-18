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
    def __init__(self, adapter, capacity, managed_fingerprint=None):
        self.adapter = adapter
        self.managed_fingerprint = managed_fingerprint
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
                if self.managed_fingerprint:
                    from .managed import publish_health
                    publish_health(self.managed_fingerprint)
        finally:
            if self.managed_fingerprint:
                from .managed import clear_health
                clear_health()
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
    def __init__(self, adapters, capacity=2, *, managed_fingerprint=None):
        # CLI puts RTSP first when enabled. Secondary sinks cannot mask its failure.
        self.workers = [OutputWorker(a, capacity, managed_fingerprint if i == 0 else None)
                        for i, a in enumerate(adapters)]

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
            mask = np.zeros((h, w), dtype=np.uint8)
            cv2.fillPoly(mask, [points], 255)
            bgra = cv2.cvtColor(image, cv2.COLOR_BGR2BGRA)
            bgra[:,:,3] = mask
            if not cv2.imwrite(str(folder / f"mask-{idx}.png"), bgra):
                raise OSError("mask image write failed")

    def close(self):
        pass


class SQLiteOutputAdapter:
    """Optional frame-result snapshot store, not the complete logical ERD."""
    def __init__(self, path):
        self.path = Path(path)
        self.connection = None

    def publish(self, result):
        import sqlite3
        if self.connection is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.connection = sqlite3.connect(self.path)
            self.connection.execute("PRAGMA journal_mode=WAL")
            self.connection.execute(
                "CREATE TABLE IF NOT EXISTS frame_result ("
                "frame_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, "
                "sequence_number INTEGER NOT NULL, payload TEXT NOT NULL, "
                "UNIQUE(session_id, sequence_number))"
            )
        frame = result.frame
        with self.connection:
            self.connection.execute(
                "INSERT OR REPLACE INTO frame_result VALUES (?, ?, ?, ?)",
                (str(frame.frame_id), str(frame.session_id), frame.sequence_number,
                 json.dumps(result.metadata(), default=str, allow_nan=False)),
            )

    def close(self):
        if self.connection is not None:
            self.connection.close()
            self.connection = None
