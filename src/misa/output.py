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
        self.workers = [OutputWorker(a, capacity) for a in adapters]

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
