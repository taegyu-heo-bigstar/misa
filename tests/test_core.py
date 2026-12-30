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


def test_unified_single_pass_segmentation_and_track_linkage():
    from misa.domain import TrackObservation
    from misa.processing import Tracker

    class UnifiedSeg(DetectionMisa):
        eye = ShinigamiEye("fake-seg.pt", "ultralytics", "segmentation")
        def __init__(self):
            self.inits = 0
            self.calls = 0
            self.shutdowns = 0
        def initialize(self):
            self.inits += 1
        def detect(self, frame):
            raise AssertionError("should use single-pass detect_and_segment")
        def detect_and_segment(self, frame):
            self.calls += 1
            det = Detection((1., 2., 10., 12.), 0, "person", 0.95)
            seg = {"detection_id": str(det.detection_id), "polygon": [[1, 2], [10, 2], [10, 12]]}
            return [det], [seg]
        def shutdown(self):
            self.shutdowns += 1

    class FakeTracker(Tracker):
        def reset(self): pass
        def update(self, frame, detections):
            return [TrackObservation(7, d.box, d.class_id, d.confidence, d.detection_id, uuid4())
                    for d in detections]

    seg = UnifiedSeg()
    engine = PipelineEngine(seg, tracker=FakeTracker(), segmenter=seg)
    engine.initialize()
    res = engine.execute(frame())
    assert seg.inits == 1 and seg.calls == 1
    assert len(res.detections) == 1 and len(res.segmentations) == 1
    assert res.segmentations[0]["detection_id"] == str(res.detections[0].detection_id)
    assert res.segmentations[0]["local_track_id"] == 7
    engine.shutdown()
    assert seg.shutdowns == 1


def test_application_reconnect_recovers_and_exhausts():
    from misa.application import MisaApplication
    from misa.output import OutputRouter

    class FlakySource:
        def __init__(self, fail_times):
            self.opens = 0
            self.reads = 0
            self.fail_times = fail_times
        def open(self):
            self.opens += 1
        def read(self):
            self.reads += 1
            if self.reads <= self.fail_times:
                raise ConnectionError("lost")
            if self.reads == self.fail_times + 2:
                app.stop()
                return None
            return np.zeros((16, 16, 3), dtype=np.uint8), self.reads * 1000
        def close(self):
            pass

    class NullSink:
        def __init__(self):
            self.count = 0
        def publish(self, item):
            self.count += 1
        def close(self):
            pass

    class CountingTracker:
        def __init__(self):
            self.resets = 0
        def reset(self):
            self.resets += 1
        def update(self, frame, detections):
            return []

    src = FlakySource(fail_times=1)
    sink = NullSink()
    tracker = CountingTracker()
    app = MisaApplication(src, PipelineEngine(FakeMisa(), tracker=tracker), OutputRouter([sink]),
                          reconnect_attempts=2, reconnect_initial_delay=0.01, reconnect_max_delay=0.02)
    assert app.run() == 0
    assert app.reconnects == 1 and app.processed == 1 and sink.count == 1
    assert tracker.resets == 2  # initial reset + post-reconnect reset

    # Exhausting reconnect attempts returns failure exit code.
    bad_src = FlakySource(fail_times=10)
    app2 = MisaApplication(bad_src, PipelineEngine(FakeMisa()), OutputRouter([NullSink()]),
                           reconnect_attempts=1, reconnect_initial_delay=0.01, reconnect_max_delay=0.02)
    assert app2.run() == 1
    assert app2.reconnects == 1


def test_local_vlm_config_and_chat_completions():
    import httpx
    from misa.config import SemanticConfig
    from misa.semantic import RemoteMisa

    # Loopback local VLM does not require allow_external.
    cfg = SemanticConfig(enabled=True, provider="local", base_url="http://127.0.0.1:11434/v1", model="qwen2.5vl:7b")
    assert cfg.base_url == "http://127.0.0.1:11434/v1"

    # Non-loopback local VLM still requires explicit allow_external.
    with pytest.raises(ValidationError):
        SemanticConfig(enabled=True, provider="local", base_url="http://10.0.0.5:11434/v1")

    # Embedded credentials in base_url are rejected.
    with pytest.raises(ValidationError):
        SemanticConfig(enabled=True, provider="local", base_url="http://user:pass@127.0.0.1:11434/v1")

    seen = {}
    def handler(request):
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "one person walking"}}]})

    misa = RemoteMisa(cfg)
    misa.initialize()
    misa.client.close()
    misa.client = httpx.Client(transport=httpx.MockTransport(handler))
    try:
        out = misa.analyze(np.zeros((16, 16, 3), dtype=np.uint8))
        assert out == "one person walking"
        assert seen["url"] == "http://127.0.0.1:11434/v1/chat/completions"
        assert seen["body"]["model"] == "qwen2.5vl:7b"
    finally:
        misa.shutdown()

