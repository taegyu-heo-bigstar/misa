"""Optional YOLO instance segmentation, with single-pass detection + mask support."""
from dataclasses import asdict
from .domain import Detection, ShinigamiEye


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

    def detect_and_segment(self, frame):
        if self.model is None:
            raise RuntimeError("segmenter not initialized")
        result = self.model.predict(
            frame.data,
            conf=self.config.confidence,
            imgsz=getattr(self.config, "image_size", 640),
            device=self.config.device,
            verbose=False,
        )[0]
        if result.boxes is None:
            return [], []
        rows = result.boxes.data.detach().cpu().numpy()
        names = getattr(result, "names", {}) or {}
        detections = [
            Detection(
                tuple(float(v) for v in row[:4]),
                int(row[-1]),
                str(names.get(int(row[-1]), int(row[-1]))),
                float(row[-2]),
            )
            for row in rows
        ]
        if result.masks is None:
            return detections, []
        eye_dict = asdict(self.eye)
        segmentations = [
            {
                "detection_id": str(det.detection_id),
                "polygon": points.tolist(),
                "coordinate_space": "source_pixels_xy",
                "class_id": det.class_id,
                "class_name": det.class_name,
                "confidence": det.confidence,
                "eye": eye_dict,
            }
            for det, points in zip(detections, result.masks.xy)
        ]
        return detections, segmentations

    def detect(self, frame):
        return self.detect_and_segment(frame)[0]

    def segment(self, frame):
        return self.detect_and_segment(frame)[1]

    def shutdown(self):
        self.model = None
