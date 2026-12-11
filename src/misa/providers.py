"""Function-specific inference ports and Ultralytics adapter."""
from abc import ABC, abstractmethod
from .domain import Frame, Detection, ShinigamiEye


class Misa(ABC):
    @property
    @abstractmethod
    def eye(self) -> ShinigamiEye: ...
    @abstractmethod
    def initialize(self) -> None: ...
    @abstractmethod
    def shutdown(self) -> None: ...


class DetectionMisa(Misa):
    @abstractmethod
    def detect(self, frame: Frame) -> list[Detection]: ...


class UltralyticsMisa(DetectionMisa):
    def __init__(self, config):
        self.config = config
        self._model = None
        self._eye = ShinigamiEye(config.model, "ultralytics", license="AGPL-3.0")

    @property
    def eye(self):
        return self._eye

    def initialize(self):
        from ultralytics import YOLO
        self._model = YOLO(self.config.model, task="detect")

    def detect(self, frame):
        if self._model is None:
            raise RuntimeError("provider not initialized")
        result = self._model.predict(
            frame.data, conf=self.config.confidence, imgsz=self.config.image_size,
            device=self.config.device, verbose=False,
        )[0]
        boxes = result.boxes
        if boxes is None:
            return []
        rows = boxes.data.detach().cpu().numpy()
        return [
            Detection(tuple(float(v) for v in row[:4]), int(row[-1]),
                      str(result.names[int(row[-1])]), float(row[-2]))
            for row in rows
        ]

    def shutdown(self):
        self._model = None
