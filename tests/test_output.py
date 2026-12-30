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


def test_sqlite_batched_commits_and_detection_event_table(tmp_path):
    import sqlite3
    from uuid import uuid4
    import numpy as np
    from misa.domain import Detection, Frame, ProcessingResult, ShinigamiEye, TrackObservation
    from misa.output import SQLiteOutputAdapter

    db_path = tmp_path / "out.sqlite"
    adapter = SQLiteOutputAdapter(db_path, batch_size=10, flush_interval=60.0)
    sid = uuid4()
    eye = ShinigamiEye("fake", "test")
    for seq in range(5):
        det = Detection((1.0, 2.0, 10.0, 20.0), 0, "person", 0.9)
        trk = TrackObservation(42, det.box, 0, 0.9, det.detection_id, uuid4())
        res = ProcessingResult(Frame(sid, seq, np.zeros((16, 16, 3), dtype=np.uint8), seq * 1000),
                               eye, [det], [trk], 1.5)
        adapter.publish(res)
    adapter.close()

    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM frame_result").fetchone() == (5,)
        rows = db.execute(
            "SELECT class_name, local_track_id FROM detection_event WHERE session_id=? AND class_name='person'",
            (str(sid),),
        ).fetchall()
        assert len(rows) == 5 and all(r == ("person", 42) for r in rows)
        indexes = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
        assert "idx_detection_event_session_class" in indexes
        assert "idx_detection_event_session_track" in indexes


def test_image_adapter_crops_polygon_mask(tmp_path):
    from uuid import uuid4
    import cv2
    import numpy as np
    from misa.domain import Frame, ProcessingResult, ShinigamiEye
    from misa.output import ImageOutputAdapter

    out_dir = tmp_path / "imgs"
    adapter = ImageOutputAdapter(out_dir, interval_seconds=0.1, kinds=("mask",), media_time=True)
    img = np.full((200, 300, 3), 128, dtype=np.uint8)
    frame = Frame(uuid4(), 0, img, 1_000_000_000)
    res = ProcessingResult(
        frame, ShinigamiEye("seg", "test"), [], [], 1.0,
        segmentations=[{"polygon": [[10, 20], [50, 20], [50, 70], [10, 70]]}],
    )
    adapter.publish(res)
    mask_path = out_dir / str(frame.session_id) / str(frame.frame_id) / "mask-0.png"
    assert mask_path.is_file()
    saved = cv2.imread(str(mask_path), cv2.IMREAD_UNCHANGED)
    assert saved.shape == (51, 41, 4)
    assert int(saved[25, 20, 3]) == 255

