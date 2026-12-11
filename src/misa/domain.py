"""Runtime domain objects; no inference or transport dependencies."""
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from uuid import UUID, uuid4
import time
import numpy as np


@dataclass(frozen=True, slots=True)
class ShinigamiEye:
    """Model specification owned by a Misa inference provider."""
    name: str
    misa_id: str
    task_type: str = "detection"
    version: str = "unspecified"
    license: str = "unspecified"


@dataclass(slots=True)
class Frame:
    session_id: UUID
    sequence_number: int
    data: np.ndarray
    pts_ns: int | None = None
    frame_id: UUID = field(default_factory=uuid4)
    received_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    received_monotonic: float = field(default_factory=time.monotonic)


@dataclass(frozen=True, slots=True)
class Detection:
    box: tuple[float, float, float, float]
    class_id: int
    class_name: str
    confidence: float
    detection_id: UUID = field(default_factory=uuid4)


@dataclass(frozen=True, slots=True)
class TrackObservation:
    local_track_id: int
    box: tuple[float, float, float, float]
    class_id: int
    confidence: float
    detection_id: UUID | None
    track_uid: UUID


@dataclass(slots=True)
class ProcessingResult:
    frame: Frame
    eye: ShinigamiEye
    detections: list[Detection]
    tracks: list[TrackObservation]
    elapsed_ms: float
    segmentations: list[dict] = field(default_factory=list)
    analyses: list[dict] = field(default_factory=list)

    def metadata(self) -> dict:
        f = self.frame
        return {
            "schema_version": "0.0.1",
            "session_id": str(f.session_id),
            "frame_id": str(f.frame_id),
            "sequence_number": f.sequence_number,
            "pts_ns": f.pts_ns,
            "received_at": f.received_at.isoformat(),
            "width": f.data.shape[1], "height": f.data.shape[0],
            "coordinate_space": "source_pixels_xyxy",
            "misa_id": self.eye.misa_id,
            "eye": asdict(self.eye),
            "detections": [asdict(x) for x in self.detections],
            "tracks": [asdict(x) for x in self.tracks],
            "segmentations": self.segmentations,
            "analyses": self.analyses,
            "processing_ms": self.elapsed_ms,
        }
