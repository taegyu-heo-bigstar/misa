import json
from uuid import uuid4
import numpy as np
import pytest
from pydantic import ValidationError
from misa.buffer import BoundedBuffer
from misa.config import Config
from misa.domain import Frame, Detection, ShinigamiEye
from misa.processing import PipelineEngine
from misa.output import MetadataOutputAdapter
from misa.providers import DetectionMisa


class FakeMisa(DetectionMisa):
    eye = ShinigamiEye("fake", "test")
    def initialize(self):
        self.ready = True
    def detect(self, frame):
        assert self.ready
        return [Detection((1., 2., 10., 12.), 0, "object", .9)]
    def shutdown(self):
        self.ready = False


def frame(session=None, seq=0):
    return Frame(session or uuid4(), seq, np.zeros((16, 16, 3), dtype=np.uint8))


def test_buffer_drop_oldest():
    b = BoundedBuffer(2)
    for i in range(3):
        b.push(i)
    assert len(b) == 2 and b.dropped == 1
    assert [b.pop(), b.pop()] == [1, 2]


def test_buffer_close():
    b = BoundedBuffer(1)
    b.close()
    assert not b.push(3)
    assert b.pop() is None


def test_config_routes():
    with pytest.raises(ValidationError):
        Config.model_validate({"input": {"uri": "rtsp://a:8554/x"},
                               "output": {"uri": "rtsp://a:8554/x"}})


def test_config_rejects_unknown():
    with pytest.raises(ValidationError):
        Config.model_validate({"unknown": True})


def test_config_rejects_invalid_uri():
    with pytest.raises(ValidationError):
        Config.model_validate({"input": {"uri": "file:///tmp/test"}})


def test_config_defaults():
    assert Config().vision.model == "yolo26n.pt"
    assert Config().frame_queue_size == 2


def test_standalone_cli_run(monkeypatch, capsys):
    from misa import cli
    from misa.application import MisaApplication

    monkeypatch.delenv("MISA_MANAGED_CONFIG", raising=False)
    monkeypatch.delenv("WATARI_DISCOVERY", raising=False)
    monkeypatch.setattr(cli.signal, "signal", lambda *_: None)
    monkeypatch.setattr(MisaApplication, "run", lambda self: 0)
    assert cli.main(["run"]) == 0

    monkeypatch.setenv("MISA_MANAGED_CONFIG", "/old/managed.json")
    with pytest.raises(SystemExit) as error:
        cli.main(["run"])
    assert error.value.code == 2
    assert "MISA_MANAGED_CONFIG is retired" in capsys.readouterr().err


def test_pipeline_metadata(tmp_path):
    provider = FakeMisa()
    engine = PipelineEngine(provider)
    engine.initialize()
    result = engine.execute(frame())
    assert result.detections[0].class_name == "object"
    out = MetadataOutputAdapter(tmp_path / "meta.jsonl")
    out.publish(result)
    out.close()
    meta = json.loads((tmp_path / "meta.jsonl").read_text())
    assert meta["schema_version"] == "0.0.1"
    assert meta["frame_id"] == str(result.frame.frame_id)
    assert meta["misa_id"] == "test"
    engine.shutdown()
    assert not provider.ready


def test_pipeline_order_and_reset():
    engine = PipelineEngine(FakeMisa())
    engine.initialize()
    f = frame()
    engine.execute(f)
    with pytest.raises(ValueError):
        engine.execute(f)
    with pytest.raises(ValueError):
        engine.execute(frame())
    engine.reset()
    engine.execute(frame())
    engine.shutdown()


def test_provider_swap():
    engine = PipelineEngine(FakeMisa())
    engine.initialize()
    assert engine.execute(frame()).tracks == []
    engine.shutdown()


def test_external_api_requires_opt_in():
    with pytest.raises(ValidationError):
        Config.model_validate({"semantic": {"enabled": True}})


def test_segmentation_disabled_by_default():
    assert not Config().segmentation.enabled
    assert not Config().semantic.enabled


def test_segmentation_injection():
    class Segmenter:
        def initialize(self): pass
        def segment(self, frame): return [{"polygon": [[1, 2], [2, 3], [3, 1]]}]
        def shutdown(self): pass
    engine = PipelineEngine(FakeMisa(), segmenter=Segmenter())
    engine.initialize()
    assert len(engine.execute(frame()).metadata()["segmentations"]) == 1
    engine.shutdown()


def test_async_semantic():
    import time
    from misa.semantic import AsyncInferenceManager, SemanticMisa
    class FakeSemantic(SemanticMisa):
        eye = ShinigamiEye("fake-vlm", "test", "semantic")
        def analyze(self, image):
            return "object"
    manager = AsyncInferenceManager(FakeSemantic(), 60, 10, 1)
    engine = PipelineEngine(FakeMisa(), semantic=manager)
    engine.initialize()
    try:
        f = frame()
        engine.execute(f)
        next(iter(manager.pending)).result(timeout=2)
        result = engine.execute(frame(f.session_id, 1))
        assert result.analyses[0]["frame_id"] == str(f.frame_id)
        assert result.analyses[0]["text"] == "object"
        engine.reset()
        assert engine.execute(frame()).analyses == []
    finally:
        engine.shutdown()


def test_sqlite_snapshot(tmp_path):
    import sqlite3
    from misa.output import SQLiteOutputAdapter
    engine = PipelineEngine(FakeMisa())
    engine.initialize()
    result = engine.execute(frame())
    path = tmp_path / "result.sqlite"
    out = SQLiteOutputAdapter(path)
    out.publish(result)
    out.close()
    with sqlite3.connect(path) as db:
        row = db.execute("SELECT frame_id, payload FROM frame_result").fetchone()
    assert row[0] == str(result.frame.frame_id)
    assert json.loads(row[1])["misa_id"] == "test"
    engine.shutdown()
