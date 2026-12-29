from threading import Event

from misa.output import OutputRouter


class Sink:
    def __init__(self, *, fail=False):
        self.published = Event()
        self.closed = Event()
        self.fail = fail

    def publish(self, item):
        if self.fail:
            raise RuntimeError("video output lost")
        self.published.set()

    def close(self):
        self.closed.set()


def test_failed_video_does_not_stop_metadata():
    video, metadata = Sink(fail=True), Sink()
    router = OutputRouter([video, metadata])
    router.start()
    try:
        router.publish("frame")
        assert video.closed.wait(2)
        assert metadata.published.wait(2)
        metadata.published.clear()
        router.publish("next frame")
        assert metadata.published.wait(2)
        assert [status["failed"] for status in router.status()] == [True, False]
    finally:
        router.shutdown()


def test_metadata_only_and_clean_shutdown():
    sink = Sink()
    router = OutputRouter([sink])
    router.start()
    router.publish("frame")
    router.shutdown()
    assert sink.published.is_set() and sink.closed.is_set()
    assert not router.status()[0]["failed"]
