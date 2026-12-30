"""Ordered detection and tracking stages."""
from abc import ABC, abstractmethod
from types import SimpleNamespace
from uuid import uuid4
import time
import logging
import numpy as np
from .domain import TrackObservation, ProcessingResult


class Tracker(ABC):
    @abstractmethod
    def update(self, frame, detections) -> list[TrackObservation]: ...
    @abstractmethod
    def reset(self): ...


class ByteTrackAdapter(Tracker):
    def __init__(self, track_buffer=30):
        self.args = SimpleNamespace(track_high_thresh=0.25, track_low_thresh=0.1,
                                    new_track_thresh=0.25, track_buffer=track_buffer,
                                    match_thresh=0.8, fuse_score=True)
        self._tracker = None
        self._ids = {}

    def reset(self):
        from ultralytics.trackers.byte_tracker import BYTETracker
        self._tracker = BYTETracker(self.args)
        self._ids.clear()

    def update(self, frame, detections):
        from ultralytics.engine.results import Boxes
        if self._tracker is None:
            self.reset()
        rows = np.asarray([(*d.box, d.confidence, d.class_id) for d in detections],
                          dtype=np.float32).reshape(-1, 6)
        boxes = Boxes(rows, frame.data.shape[:2])
        result = self._tracker.update(boxes, frame.data)
        observations = []
        for row in result:
            track_id, idx = int(row[4]), int(row[7])
            uid = self._ids.get(track_id)
            if uid is None:
                uid = self._ids[track_id] = uuid4()
            observations.append(TrackObservation(
                track_id, tuple(float(x) for x in row[:4]), int(row[6]),
                float(row[5]), detections[idx].detection_id if 0 <= idx < len(detections) else None,
                uid,
            ))
        # Only retain identities of tracks that ByteTrack still considers live or lost.
        active = {int(t.track_id) for t in self._tracker.tracked_stracks + self._tracker.lost_stracks}
        self._ids = {k: v for k, v in self._ids.items() if k in active}
        return observations


class PipelineEngine:
    """Sequential P0 path; adapters injected for testing and replacement."""
    def __init__(self, provider, tracker=None, segmenter=None, semantic=None):
        self.provider, self.tracker = provider, tracker
        self.segmenter, self.semantic = segmenter, semantic
        self.segmentation_errors = 0
        self._session = None
        self._last = -1

    def initialize(self):
        self.provider.initialize()
        if self.segmenter is not None and self.segmenter is not self.provider:
            self.segmenter.initialize()
        if self.semantic is not None:
            self.semantic.initialize()
        self.reset()

    def reset(self):
        self._session, self._last = None, -1
        if self.tracker is not None:
            self.tracker.reset()

    def execute(self, frame):
        if self._session is None:
            self._session = frame.session_id
        if frame.session_id != self._session or frame.sequence_number <= self._last:
            raise ValueError("out-of-order frame or wrong session")
        self._last = frame.sequence_number
        started = time.monotonic()
        unified = self.segmenter is self.provider and hasattr(self.provider, "detect_and_segment")
        if unified:
            detections, segmentations = self.provider.detect_and_segment(frame)
        else:
            detections = self.provider.detect(frame)
            segmentations = []
        tracks = self.tracker.update(frame, detections) if self.tracker is not None else []
        result = ProcessingResult(frame, self.provider.eye, detections, tracks, 0., segmentations=segmentations)
        if not unified and self.segmenter is not None:
            try:
                result.segmentations = self.segmenter.segment(frame)
            except Exception as exc:
                self.segmentation_errors += 1
                logging.getLogger(__name__).warning("segmentation failed (%s)", type(exc).__name__)
        if result.segmentations and tracks:
            track_by_det = {str(t.detection_id): t.local_track_id for t in tracks if t.detection_id is not None}
            for seg in result.segmentations:
                det_id = seg.get("detection_id")
                if det_id and det_id in track_by_det:
                    seg["local_track_id"] = track_by_det[det_id]
        if self.semantic is not None:
            self.semantic.process(result)
        result.elapsed_ms = (time.monotonic() - started) * 1000
        return result

    def shutdown(self):
        try:
            if self.semantic is not None:
                self.semantic.shutdown()
        finally:
            try:
                if self.segmenter is not None and self.segmenter is not self.provider:
                    self.segmenter.shutdown()
            finally:
                self.provider.shutdown()
