"""GUI integration with a real H.264 round trip and deterministic inference."""

import json
import sqlite3
import time
from fractions import Fraction
from threading import Event

import av
import numpy as np
import pytest
from fastapi.testclient import TestClient

from misa.domain import Detection, ShinigamiEye
from misa.gui.jobs import ACTIVE
from misa.gui.server import create_app
from misa.gui.video import VideoWriter
from misa.processing import PipelineEngine


class Detector:
    eye = ShinigamiEye("test", "test")

    def __init__(self):
        self.first = Event()
        self.release = Event()
        self.release.set()

    def initialize(self):
        pass

    def detect(self, frame):
        self.first.set()
        assert self.release.wait(5)
        return [Detection((1.0, 2.0, 20.0, 16.0), 0, "object", 0.91)]

    def shutdown(self):
        pass


@pytest.fixture
def video(tmp_path):
    path = tmp_path / "in.mp4"
    with av.open(str(path), mode="w") as out:
        stream = out.add_stream("libx264", rate=10)
        stream.width, stream.height = 48, 32
        stream.pix_fmt = "yuv420p"
        for t in [0, 1, 2, 4, 8, 9]:
            frame = av.VideoFrame.from_ndarray(np.full((32, 48, 3), t * 20, dtype=np.uint8), "bgr24")
            frame.pts = t
            frame.time_base = Fraction(1, 10)
            out.mux(stream.encode(frame))
        out.mux(stream.encode())
    return path.read_bytes()


def client(root, detector=None):
    app = create_app(root, lambda _: PipelineEngine(detector or Detector()))
    return TestClient(app, base_url="http://localhost", headers={"X-Misa": "1"})


def probe(c, video):
    response = c.post("/api/upload", content=video)
    assert response.status_code == 200
    info = response.json()
    assert info["preview"].startswith("data:image/jpeg;base64,")
    assert info["width"] == 48 and info["count"] == 6
    return {"name": "test", "outputs": ["mp4", "jsonl", "sqlite", "images"], "token": info["token"]}


def wait_for(c, predicate):
    for _ in range(200):
        j = c.get("/api/state").json()["job"]
        if predicate(j):
            return j
        time.sleep(0.02)
    pytest.fail("timeout waiting for job")


def finished(c):
    return wait_for(c, lambda j: j["state"] not in ACTIVE)


def test_file_workflow_and_restart(tmp_path, video):
    with client(tmp_path) as c:
        assert "Misa" in c.get("/").text
        assert c.get("/static/app.js").status_code == 200
        opts = probe(c, video)
        uid = c.post("/api/start", json=opts).json()["id"]
        j = finished(c)
        assert j["state"] == "done" and j["frames"] == 6 and not j["dropped"]
        assert j["preview"]["sequence_number"] == 5
        assert not list(tmp_path.glob(".upload-*"))
        assert c.post("/api/start", json=opts).status_code == 400
        path = tmp_path / j["folder"]
        assert not list(path.glob("*.part"))
        with av.open(str(path / "processed.mp4")) as check:
            times = [round(f.pts * f.time_base, 2) for f in check.decode(video=0)]
            assert times == [Fraction(t, 10) for t in [0, 1, 2, 4, 8, 9]]
        db = sqlite3.connect(path / "results.sqlite")
        assert db.execute("SELECT count(*) FROM frame_result").fetchone() == (6,)
        db.close()
    with client(tmp_path) as c:
        assert c.get("/api/history").json()[0]["id"] == uid
        listing = c.get("/api/results/" + uid).json()["files"]
        assert {f["kind"] for f in listing} == set(opts["outputs"])
        url = "/api/files/" + uid + "/"
        r = c.get(url + "processed.mp4?view=true", headers={"Range": "bytes=0-15"})
        assert r.status_code == 206 and len(r.content) == 16
        lines = c.get(url + "metadata.jsonl").text.splitlines()
        assert [json.loads(row)["sequence_number"] for row in lines] == list(range(6))
        assert c.get(url + "session.json").status_code == 404
        (path / "metadata.jsonl").unlink()
        assert c.get("/api/results/" + uid).json()["outputs"]["jsonl"]["status"] == "missing"
        assert c.get(url + "metadata.jsonl").status_code == 404


@pytest.mark.parametrize("action,expected,count", [("resume", "done", 6), ("stop", "stopped", 1)])
def test_pause_and_exclusive_session(tmp_path, video, action, expected, count):
    d = Detector()
    d.release.clear()
    with client(tmp_path, d) as c:
        opts = probe(c, video)
        uid = c.post("/api/start", json=opts).json()["id"]
        url = "/api/jobs/" + uid + "/"
        try:
            assert d.first.wait(3)
            assert c.post("/api/start", json=opts).status_code == 409
            assert c.get("/api/files/" + uid + "/metadata.jsonl").status_code == 404
            assert c.post(url + "pause").is_success
        finally:
            d.release.set()
        paused = wait_for(c, lambda j: j["state"] == "paused")
        assert paused["frames"] == 1
        assert c.post(url + action).is_success
        j = finished(c)
        assert j["state"] == expected and j["frames"] == count
        assert c.post(url + "stop").status_code == 409


def test_partial_failure_and_recovery(tmp_path, video, monkeypatch):
    close = VideoWriter.close

    def broken_close(self):
        close(self)
        raise OSError("simulated finalization failure")

    monkeypatch.setattr(VideoWriter, "close", broken_close)
    with client(tmp_path) as c:
        uid = c.post("/api/start", json=probe(c, video)).json()["id"]
        j = finished(c)
        assert j["state"] == "partial"
        assert j["outputs"]["mp4"]["status"] == "failed"
        assert c.get("/api/files/" + uid + "/processed.mp4.part").status_code == 404
        assert c.get("/api/files/" + uid + "/metadata.jsonl").is_success
    folder = tmp_path / j["folder"]
    path = folder / "session.json"
    data = json.loads(path.read_text())
    data["state"] = "running"
    path.write_text(json.dumps(data))
    with client(tmp_path) as c:
        result = c.get("/api/results/" + uid).json()
        assert result["interrupted"] and result["state"] == "partial"
        assert all(f["kind"] != "mp4" for f in result["files"])


def test_validation_and_local_access(tmp_path, video, monkeypatch):
    with client(tmp_path) as c:
        assert c.get("/api/state", headers={"Host": "untrusted.invalid"}).status_code == 400
        assert (
            c.post("/api/upload", content=video, headers={"Origin": "https://example.org"}).status_code
            == 403
        )
        assert c.post("/api/upload", content=b"bad").status_code == 400
        assert not list(tmp_path.glob(".upload-*"))
        assert c.post("/api/stream", json={"uri": "file:///tmp/x.mp4"}).status_code == 400
        opts = probe(c, video)
        for invalid in [
            {"name": "../test"},
            {"outputs": []},
            {"semantic": "openai"},
            {"images": ["mask"]},
            {"model": "../untrusted.pt"},
            {"outputs": ["rtsp"], "destination": "http://user:password@host/rtsp"},
        ]:
            response = c.post("/api/start", json=opts | invalid)
            assert response.status_code == 422 and "password" not in response.text
        assert c.delete("/api/input/" + opts["token"]).is_success
        assert not list(tmp_path.glob(".upload-*"))
    monkeypatch.setenv("MISA_MANAGED_CONFIG", "/private.json")
    with client(tmp_path) as c:
        assert c.get("/api/state").json() == {"managed": True}
        assert c.get("/api/history").status_code == 403
        assert c.post("/api/upload", content=video).status_code == 403


def test_stream_isolation_and_secret_redaction(tmp_path, video, monkeypatch):
    from misa.gui import jobs, server
    from misa.gui.video import inspect, source

    sample = tmp_path / "sample.mp4"
    sample.write_bytes(video)
    monkeypatch.setattr(server, "inspect", lambda _: inspect(sample))

    class Live:
        def __init__(self, uri, stop):
            self.stop = stop
            self.queue = self
            self.dropped = 0

        def __iter__(self):
            with source(sample) as (_, frames):
                for raw in frames:
                    if self.stop.wait(0.06):
                        return
                    yield raw, time.monotonic_ns()

    monkeypatch.setattr(jobs, "LiveFrames", Live)
    with client(tmp_path) as c:
        r = c.post("/api/stream", json={"uri": "rtsp://reader:private@camera:8554/in"})
        token = r.json()["token"]
        opts = {
            "token": token,
            "name": "live",
            "outputs": ["jsonl", "rtsp"],
            "destination": "rtsp://camera:8554/in",
        }
        assert c.post("/api/start", json=opts).status_code == 400
        opts.update(outputs=["jsonl"], destination=None)
        uid = c.post("/api/start", json=opts).json()["id"]
        wait_for(c, lambda j: j["frames"] > 0)
        assert c.post("/api/jobs/" + uid + "/pause").status_code == 409
        assert c.post("/api/jobs/" + uid + "/stop").is_success
        assert finished(c)["state"] == "done"
        for url in ["state", "history", "results/" + uid]:
            body = c.get("/api/" + url).text
            assert "reader:private" not in body and "camera:8554" not in body
