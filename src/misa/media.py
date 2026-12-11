"""GStreamer RTSP input/output. GI is imported lazily."""
import time
import numpy as np


def gst_modules():
    import gi
    gi.require_version("Gst", "1.0")
    gi.require_version("GstVideo", "1.0")
    from gi.repository import Gst, GstVideo
    Gst.init(None)
    return Gst, GstVideo


def check_bus(Gst, pipeline):
    message = pipeline.get_bus().pop_filtered(Gst.MessageType.ERROR | Gst.MessageType.EOS)
    if message is not None:
        # GStreamer debug strings can contain credentials or stream addresses.
        raise RuntimeError("media pipeline error" if message.type == Gst.MessageType.ERROR else "media EOS")


class GStreamerInputAdapter:
    def __init__(self, config):
        self.config = config
        self.pipeline = None

    def open(self):
        self.Gst, self.Video = gst_modules()
        G = self.Gst
        self.pipeline = G.parse_launch(
            "rtspsrc name=src protocols=tcp ! rtph264depay ! h264parse ! "
            "avdec_h264 ! videoconvert ! video/x-raw,format=BGR ! "
            "appsink name=sink sync=false max-buffers=2 drop=true"
        )
        src = self.pipeline.get_by_name("src")
        src.set_property("location", self.config.uri)
        src.set_property("latency", self.config.latency_ms)
        src.set_property("drop-on-latency", True)
        self.sink = self.pipeline.get_by_name("sink")
        if self.pipeline.set_state(G.State.PLAYING) == G.StateChangeReturn.FAILURE:
            raise RuntimeError("input start failed")
        self.last_sample = time.monotonic()

    def read(self):
        G = self.Gst
        check_bus(G, self.pipeline)
        sample = self.sink.emit("try-pull-sample", 200 * G.MSECOND)
        if sample is None:
            if time.monotonic() - self.last_sample >= self.config.timeout_seconds:
                raise TimeoutError("input frame timeout")
            return None
        self.last_sample = time.monotonic()
        info = self.Video.VideoInfo.new_from_caps(sample.get_caps())
        buffer = sample.get_buffer()
        meta = self.Video.buffer_get_video_meta(buffer)
        stride = int(meta.stride[0] if meta else info.stride[0])
        offset = int(meta.offset[0] if meta else info.offset[0])
        ok, mapping = buffer.map(G.MapFlags.READ)
        if not ok:
            raise RuntimeError("could not map input frame")
        try:
            image = np.ndarray((info.height, info.width, 3), dtype=np.uint8,
                               buffer=mapping.data, offset=offset,
                               strides=(stride, 3, 1)).copy()
        finally:
            buffer.unmap(mapping)
        return image, None if buffer.pts == G.CLOCK_TIME_NONE else int(buffer.pts)

    def close(self):
        if self.pipeline is not None:
            self.pipeline.set_state(self.Gst.State.NULL)
            self.pipeline = None


class VideoOutputAdapter:
    def __init__(self, config):
        self.config = config
        self.pipeline = None

    def _open(self, width, height):
        self.Gst, self.Video = gst_modules()
        G = self.Gst
        self.pipeline = G.parse_launch(
            "appsrc name=src is-live=true format=time block=false max-buffers=2 "
            "leaky-type=downstream ! queue max-size-buffers=2 max-size-bytes=0 "
            "max-size-time=0 leaky=downstream ! videoconvert ! video/x-raw,format=I420 ! "
            "x264enc tune=zerolatency speed-preset=ultrafast key-int-max=15 bitrate=2000 ! "
            "h264parse ! rtspclientsink name=sink protocols=tcp"
        )
        self.src = self.pipeline.get_by_name("src")
        caps = G.Caps.from_string(
            f"video/x-raw,format=BGR,width={width},height={height},framerate={self.config.fps}/1"
        )
        self.src.set_property("caps", caps)
        self.pipeline.get_by_name("sink").set_property("location", self.config.uri)
        self.info = self.Video.VideoInfo.new_from_caps(caps)
        self.shape = (height, width)
        self.origin = time.monotonic_ns()
        self.last_pts = -1
        if self.pipeline.set_state(G.State.PLAYING) == G.StateChangeReturn.FAILURE:
            raise RuntimeError("video output start failed")

    def publish(self, result):
        import cv2
        image = result.frame.data.copy()
        h, w = image.shape[:2]
        if self.pipeline is None:
            self._open(w, h)
        if self.shape != (h, w):
            raise RuntimeError("input resolution changed; restart output")
        G = self.Gst
        check_bus(G, self.pipeline)
        for segmentation in result.segmentations:
            points = np.asarray(segmentation["polygon"], dtype=np.int32)
            if len(points) >= 3:
                cv2.polylines(image, [points], True, (220, 100, 0), 2)
        for det in result.detections:
            x1,y1,x2,y2 = map(int, det.box)
            cv2.rectangle(image, (x1,y1), (x2,y2), (0,180,0), 2)
            cv2.putText(image, f"{det.class_name} {det.confidence:.2f}",
                        (x1,max(12,y1-4)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0,180,0), 1)
        for track in result.tracks:
            x1,y1,x2,y2 = map(int, track.box)
            cv2.putText(image, f"ID {track.local_track_id}", (x1,min(h-1,y2+15)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0,200,255), 2)
        # BGR rows may require padding in GStreamer.
        packed = bytearray(self.info.size)
        view = np.ndarray(image.shape, dtype=np.uint8, buffer=packed,
                          offset=int(self.info.offset[0]), strides=(int(self.info.stride[0]),3,1))
        view[:] = image
        buf = G.Buffer.new_allocate(None, len(packed), None)
        buf.fill(0, bytes(packed))
        buf.pts = max(self.last_pts + 1, time.monotonic_ns() - self.origin)
        self.last_pts = buf.pts
        buf.duration = G.SECOND // self.config.fps
        if self.src.emit("push-buffer", buf) != G.FlowReturn.OK:
            raise RuntimeError("video publish failed")

    def close(self):
        if self.pipeline is not None:
            self.src.emit("end-of-stream")
            self.pipeline.set_state(self.Gst.State.NULL)
            self.pipeline = None
