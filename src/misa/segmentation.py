"""Optional YOLO instance segmentation, independent of detection provider."""
from .domain import ShinigamiEye


class SegmentationMisa:
    def initialize(self):
        raise NotImplementedError

    def segment(self, frame):
        raise NotImplementedError

    def shutdown(self):
        raise NotImplementedError


class YOLOSegMisa(SegmentationMisa):
    def __init__(self, config):
        self.config = config
        self.eye = ShinigamiEye(config.model, "ultralytics", "segmentation", license="AGPL-3.0")
        self.model = None

    def initialize(self):
        from ultralytics import YOLO
        self.model = YOLO(self.config.model, task="segment")

    def segment(self, frame):
        from dataclasses import asdict
        result = self.model.predict(frame.data, conf=self.config.confidence,
                                    device=self.config.device, verbose=False)[0]
        if result.masks is None or result.boxes is None:
            return []
        return [
            {"polygon": points.tolist(), "coordinate_space": "source_pixels_xy",
             "class_id": int(row[-1]), "confidence": float(row[-2]),
             "eye": asdict(self.eye)}
            for points, row in zip(result.masks.xy, result.boxes.data.detach().cpu().numpy())
        ]

    def shutdown(self):
        self.model = None
