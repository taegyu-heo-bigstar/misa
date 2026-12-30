"""Application lifecycle for a single RTSP session."""
import logging
import time
from collections import deque
from threading import Event, Thread
from uuid import uuid4
from .buffer import BoundedBuffer
from .domain import Frame

log = logging.getLogger(__name__)


class MisaApplication:
    def __init__(self, source, engine, outputs, frame_capacity=2,
                 reconnect_attempts=0, reconnect_initial_delay=1.0, reconnect_max_delay=15.0):
        self.source, self.engine, self.outputs = source, engine, outputs
        self.frames = BoundedBuffer(frame_capacity)
        self.stop_event = Event()
        self.state = "IDLE"
        self.session_id = uuid4()
        self.error = None
        self.processed = 0
        self.reconnects = 0
        self.reconnect_attempts = reconnect_attempts
        self.reconnect_initial_delay = reconnect_initial_delay
        self.reconnect_max_delay = reconnect_max_delay
        self.samples = deque(maxlen=1024)

    def stop(self):
        self.stop_event.set()

    def _capture(self):
        seq = 0
        attempts = 0
        delay = self.reconnect_initial_delay
        try:
            while not self.stop_event.is_set():
                try:
                    data = self.source.read()
                except Exception as exc:
                    if self.stop_event.is_set():
                        break
                    if attempts >= self.reconnect_attempts:
                        self.error = type(exc).__name__
                        self.stop_event.set()
                        break
                    attempts += 1
                    self.reconnects += 1
                    self.state = "RECONNECTING"
                    log.warning("input stream lost (%s); reconnecting %d/%d in %.1fs",
                                type(exc).__name__, attempts, self.reconnect_attempts, delay)
                    try:
                        self.source.close()
                    except Exception:
                        pass
                    if self.stop_event.wait(delay):
                        break
                    delay = min(self.reconnect_max_delay, delay * 2)
                    try:
                        self.source.open()
                        self.state = "RUNNING"
                    except Exception as reopen_exc:
                        log.warning("input reconnect failed (%s)", type(reopen_exc).__name__)
                        if attempts >= self.reconnect_attempts:
                            self.error = type(reopen_exc).__name__
                            self.stop_event.set()
                            break
                    continue
                if data is None:
                    continue
                attempts = 0
                delay = self.reconnect_initial_delay
                image, pts = data
                self.frames.push(Frame(self.session_id, seq, image, pts))
                seq += 1
        except Exception as exc:
            if not self.stop_event.is_set():
                self.error = type(exc).__name__
                self.stop_event.set()
        finally:
            self.frames.close()

    def run(self):
        self.state = "INITIALIZING"
        capture = None
        outputs_started = False
        started = last_report = time.monotonic()
        try:
            self.engine.initialize()
            self.source.open()
            self.outputs.start()
            outputs_started = True
            capture = Thread(target=self._capture, name="capture", daemon=True)
            capture.start()
            self.state = "RUNNING"
            seen_reconnects = 0
            while not self.stop_event.is_set():
                frame = self.frames.pop(timeout=0.2)
                if frame is None:
                    continue
                if self.reconnects > seen_reconnects:
                    seen_reconnects = self.reconnects
                    if getattr(self.engine, "tracker", None) is not None:
                        self.engine.tracker.reset()
                from .shared_inference import InferenceUnavailable
                try:
                    result = self.engine.execute(frame)
                except InferenceUnavailable:
                    continue
                self.outputs.publish(result)
                self.processed += 1
                self.samples.append((time.monotonic() - frame.received_monotonic) * 1000)
                now = time.monotonic()
                if now - last_report >= 5:
                    self._report(started)
                    last_report = now
                if all(w.failed for w in self.outputs.workers):
                    raise RuntimeError("all outputs failed")
        except Exception as exc:
            self.error = type(exc).__name__
        finally:
            self.state = "STOPPING"
            self.stop()
            self.frames.close(discard=True)
            if capture is not None:
                capture.join(timeout=2)
            try:
                self.source.close()
            except Exception as exc:
                self.error = self.error or type(exc).__name__
            if capture is not None and capture.is_alive():
                capture.join(timeout=2)
                if capture.is_alive():
                    self.error = self.error or "CaptureShutdownTimeout"
            if outputs_started:
                self.outputs.shutdown()
                if any(w.thread.is_alive() for w in self.outputs.workers):
                    self.error = self.error or "OutputShutdownTimeout"
            try:
                self.engine.shutdown()
            except Exception as exc:
                self.error = self.error or type(exc).__name__
            self.state = "ERROR" if self.error else "IDLE"
            self._report(started)
        if self.error:
            log.error("session failed: %s", self.error)
            return 1
        return 0

    def _report(self, started):
        values = sorted(self.samples)
        p95 = values[max(0, int(len(values)*0.95+0.9999)-1)] if values else 0
        log.info("state=%s frames=%d fps=%.2f input_dropped=%d queue=%d p95_ms=%.1f outputs=%s",
                 self.state, self.processed, self.processed/max(0.001,time.monotonic()-started),
                 self.frames.dropped, len(self.frames), p95, self.outputs.status())
