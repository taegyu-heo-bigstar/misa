from threading import Event

from misa import managed
from misa.output import OutputRouter


class Sink:
    def __init__(self):
        self.published = Event()
        self.closed = Event()

    def publish(self, item):
        if item == "fail":
            raise RuntimeError("video output lost")
        self.published.set()

    def close(self):
        self.closed.set()


def test_only_primary_output_can_confirm_connection(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(managed, "MARKER", tmp_path / "heartbeat.json")
    video, metadata = Sink(), Sink()
    router = OutputRouter([video, metadata], managed_fingerprint="expected")
    confirmed = Event()
    publish = managed.publish_health

    def signal(fingerprint):
        publish(fingerprint)
        confirmed.set()

    monkeypatch.setattr(managed, "publish_health", signal)
    router.start()
    try:
        video_worker, metadata_worker = router.workers
        metadata_worker.queue.push("ok")
        assert metadata.published.wait(2)
        assert managed.health() == 1
        video_worker.queue.push("ok")
        assert confirmed.wait(2)
        assert managed.health() == 0
        assert capsys.readouterr().out.strip() == "expected"
        video_worker.queue.push("fail")
        assert video.closed.wait(2)
        metadata.published.clear()
        router.publish("ok")
        assert metadata.published.wait(2)
        assert video_worker.failed and not metadata_worker.failed
        assert managed.health() == 1
    finally:
        router.shutdown()


def test_metadata_only_and_clean_shutdown(tmp_path, monkeypatch):
    monkeypatch.setattr(managed, "MARKER", tmp_path / "heartbeat.json")
    sink = Sink()
    router = OutputRouter([sink], managed_fingerprint="expected")
    router.start()
    router.publish("ok")
    router.shutdown()
    assert sink.published.is_set() and not router.workers[0].failed
    assert managed.health() == 1
