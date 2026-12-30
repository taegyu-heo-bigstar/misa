"""Time-preserving local MP4 and TCP RTSP media for the workstation."""

import base64
import logging
import time
from contextlib import contextmanager
from fractions import Fraction
from pathlib import Path
from threading import Thread

import av
import cv2
import numpy as np

from ..buffer import BoundedBuffer

log = logging.getLogger(__name__)
CLOCK = Fraction(1, 90000)


def jpeg_bytes(image, width=800):
    h, w = image.shape[:2]
    if w > width:
        image = cv2.resize(image, (width, max(1, round(h * width / w))), interpolation=cv2.INTER_AREA)
    ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 83])
    if not ok:
        raise ValueError("preview")
    return data.tobytes()


def jpeg(image, width=800):
    return "data:image/jpeg;base64," + base64.b64encode(jpeg_bytes(image, width)).decode("ascii")


def overlay(result, layers):
    image = result.frame.data.copy()
    tracks = {t.detection_id: t.local_track_id for t in result.tracks}
    if "mask" in layers:
        for item in result.segmentations:
            pts = np.asarray(item["polygon"], dtype=np.int32)
            if len(pts) >= 3:
                cv2.polylines(image, [pts], True, (230, 160, 70), 2)
    for det in result.detections:
        x, y, right, bottom = map(round, det.box)
        color = (187, 245, 78)
        if "box" in layers:
            cv2.rectangle(image, (x, y), (right, bottom), color, 2)
        parts = []
        if "track" in layers and det.detection_id in tracks:
            parts.append(f"#{tracks[det.detection_id]}")
        if "label" in layers:
            parts.append(det.class_name)
        if "score" in layers:
            parts.append(f"{det.confidence:.2f}")
        if parts:
            label = "  ".join(parts)
            font = cv2.FONT_HERSHEY_SIMPLEX
            size = max(0.46, min(1.0, image.shape[1] / 1400))
            (w, h), _ = cv2.getTextSize(label, font, size, 1)
            x = max(0, min(x, image.shape[1] - w - 10))
            y = max(h + 10, y)
            cv2.rectangle(image, (x, y - h - 10), (x + w + 10, y + 2), (33, 42, 6), -1)
            cv2.putText(image, label, (x + 5, y - 5), font, size, color, 1, cv2.LINE_AA)
    return image


@contextmanager
def source(value):
    local = isinstance(value, Path)
    if local:
        # Force the demuxer and never follow external media references in uploads.
        container = av.open(
            str(value),
            format="mov",
            options={"enable_drefs": "0", "protocol_whitelist": "file", "use_absolute_path": "0"},
        )
    else:
        container = av.open(
            value,
            format="rtsp",
            timeout=(10, 10),
            options={
                "rtsp_transport": "tcp",
                "allowed_media_types": "video",
                "analyzeduration": "150000",
                "tls_verify": "1",
            },
        )
    with container:
        if not container.streams.video:
            raise ValueError("no video")
        stream = container.streams.video[0]
        if stream.codec_context.name != "h264" or stream.width * stream.height > 4096 * 2160:
            raise ValueError("unsupported format")
        duration = float(stream.duration * stream.time_base) if stream.duration else 0
        if local and (duration <= 0 or not stream.average_rate):
            raise ValueError("timing unavailable")
        rate = float(stream.average_rate or stream.guessed_rate or 25)
        variable = bool(local and stream.base_rate and stream.average_rate != stream.base_rate)
        info = {
            "variable": variable,
            "width": stream.width,
            "height": stream.height,
            "fps": round(rate, 3),
            "duration": duration if local else 0,
            "count": stream.frames if local else 0,
        }
        yield info, container.decode(stream)


def inspect(value):
    with source(value) as (info, frames):
        first = next(frames)
        if isinstance(value, Path) and first.pts is None:
            raise ValueError("missing timestamp")
        return dict(info, preview=jpeg(first.to_ndarray(format="bgr24")))


class LiveFrames:
    """The producer owns and closes its decoder even on a blocked network read."""

    def __init__(self, uri, stop, *, reconnect_attempts=5, initial_delay=1.0, max_delay=15.0):
        self.uri, self.stop = uri, stop
        self.reconnect_attempts = reconnect_attempts
        self.initial_delay = initial_delay
        self.max_delay = max_delay
        self.reconnecting = False
        self.reconnects = 0
        self.queue = BoundedBuffer(2)
        self.thread = Thread(target=self._capture, daemon=True)

    def _capture(self):
        attempts = 0
        delay = self.initial_delay
        try:
            while not self.stop.is_set():
                got_frame = False
                try:
                    with source(self.uri) as (_, frames):
                        self.reconnecting = False
                        for frame in frames:
                            got_frame = True
                            attempts = 0
                            delay = self.initial_delay
                            if self.stop.is_set() or not self.queue.push((frame, time.monotonic_ns())):
                                return
                except (ValueError, OSError, RuntimeError, av.error.FFmpegError) as exc:
                    # Decoder diagnostics can contain credentials.
                    log.warning("Stream input closed (%s)", type(exc).__name__)
                if self.stop.is_set() or attempts >= self.reconnect_attempts:
                    break
                attempts += 1
                self.reconnects += 1
                self.reconnecting = True
                log.warning("Reconnecting live stream %d/%d in %.1fs",
                            attempts, self.reconnect_attempts, delay)
                if self.stop.wait(delay):
                    break
                delay = min(self.max_delay, delay * 2) if not got_frame else self.initial_delay
        finally:
            self.reconnecting = False
            self.queue.close()

    def __iter__(self):
        self.thread.start()
        try:
            while not self.stop.is_set():
                item = self.queue.pop(0.2)
                if item is not None:
                    yield item
                elif self.queue.closed and not self.stop.is_set():
                    raise ConnectionError("stream ended")
        finally:
            self.queue.close(discard=True)


class VideoWriter:
    def __init__(self, target, fps):
        self.local = isinstance(target, Path)
        self.fps = Fraction(str(fps)).limit_denominator(1001)
        self.out = None
        self.last = -1
        self.target = target

    def _open(self, width, height):
        if width % 2 or height % 2:
            raise ValueError("H.264 requires even dimensions")
        self.out = (
            av.open(str(self.target), "w", format="mp4")
            if self.local
            else av.open(
                self.target,
                "w",
                format="rtsp",
                timeout=(8, 8),
                options={"rtsp_transport": "tcp", "tls_verify": "1"},
            )
        )
        self.stream = self.out.add_stream("libx264", rate=self.fps)
        self.stream.width, self.stream.height = width, height
        self.stream.pix_fmt = "yuv420p"
        self.stream.codec_context.time_base = CLOCK
        self.stream.time_base = CLOCK
        if not self.local:
            # A client joining an ongoing RTSP publish needs a fresh IDR promptly.
            self.stream.codec_context.gop_size = max(1, min(15, round(self.fps)))
        self.stream.options = {"preset": "veryfast", "tune": "zerolatency", "crf": "22"}
        self.out.start_encoding()

    def publish(self, image, pts_ns, duration_ns):
        h, w = image.shape[:2]
        if self.out is None:
            self._open(w, h)
        if (self.stream.width, self.stream.height) != (w, h):
            raise ValueError("resolution changed")
        pts = round(pts_ns * 90000 / 1e9)
        if not self.local and self.last >= 0 and pts - self.last < 90000 / self.fps - 1:
            return
        frame = av.VideoFrame.from_ndarray(image, format="bgr24")
        frame.pts, frame.time_base = max(pts, self.last + 1), CLOCK
        self.last = frame.pts
        for packet in self.stream.encode(frame):
            packet.duration = max(1, round(duration_ns * 90000 / 1e9))
            self.out.mux(packet)

    def close(self):
        if self.out is not None:
            try:
                for packet in self.stream.encode(None):
                    self.out.mux(packet)
            finally:
                self.out.close()
