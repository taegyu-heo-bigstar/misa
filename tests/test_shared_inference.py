import numpy as np
from fastapi.testclient import TestClient
from misa.eyes import create_app
from misa.domain import Detection

class Provider:
    def __init__(self):
        self.loads=0
    def initialize(self):
        self.loads+=1
    def shutdown(self):
        pass
    def detect(self,frame):
        return [Detection((0,0,1,1),0,"object",0.9)]

def test_two_clients_share_one_model():
    p=Provider()
    with TestClient(create_app(p,"fixture","t"*32)) as c:
        for client in ("m1","m2"):
            headers={"Authorization":"Bearer "+"t"*32,"X-Width":"2","X-Height":"2","X-Client-ID":client,"X-Request-ID":client}
            r=c.post("/infer",headers=headers,content=np.zeros((2,2,3),dtype=np.uint8).tobytes())
            assert r.status_code==200,r.text
            assert r.json()["request_id"]==client
        assert p.loads==1
        assert c.get("/models").status_code==403

def test_invalid_frame_rejected():
    with TestClient(create_app(Provider(),"fixture","t"*32)) as c:
        h={"Authorization":"Bearer "+"t"*32,"X-Width":"2","X-Height":"2","X-Client-ID":"m","X-Request-ID":"r"}
        assert c.post("/infer",headers=h,content=b"invalid").status_code==422
        assert c.post("/infer",headers={**h,"Content-Type":"text/plain"},content=b"x"*12).status_code==415
        assert c.post("/infer",headers={**h,"Content-Type":"image/jpeg"},content=b"not-jpeg").status_code==422
        oversized={**h,"X-Width":"4096","X-Height":"4096"}
        assert c.post("/infer",headers=oversized,content=b"").status_code==422


def test_eyes_accepts_jpeg_and_1440p_area():
    import cv2
    img = np.zeros((1440, 2560, 3), dtype=np.uint8)
    ok, encoded = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 75])
    assert ok
    with TestClient(create_app(Provider(), "fixture", "t" * 32)) as c:
        h = {
            "Authorization": "Bearer " + "t" * 32,
            "X-Width": "2560",
            "X-Height": "1440",
            "X-Client-ID": "m-jpeg",
            "X-Request-ID": "r-jpeg",
            "Content-Type": "image/jpeg",
        }
        r = c.post("/infer", headers=h, content=encoded.tobytes())
        assert r.status_code == 200, r.text
        assert r.json()["request_id"] == "r-jpeg"
        assert len(r.json()["detections"]) == 1


def test_remote_detection_misa_roundtrip_raw_and_jpeg(monkeypatch):
    import httpx
    from uuid import uuid4
    from misa.config import VisionConfig
    from misa.domain import Frame
    from misa.shared_inference import RemoteDetectionMisa

    token = "k" * 32
    monkeypatch.setenv("MISA_EYES_TOKEN", token)
    for encoding in ("raw", "jpeg"):
        with TestClient(create_app(Provider(), "fixture", token)) as tc:
            cfg = VisionConfig(remote_url="http://testserver", model="fixture", remote_encoding=encoding)
            remote = RemoteDetectionMisa(cfg)
            orig_client = httpx.Client
            def make_client(**kw):
                tc.headers.update(kw.get("headers", {}))
                return tc
            monkeypatch.setattr(httpx, "Client", make_client)
            remote.initialize()
            monkeypatch.setattr(httpx, "Client", orig_client)
            assert remote.remote_version_state == "DECLARED_MATCH"
            frame = Frame(uuid4(), 0, np.full((32, 48, 3), 120, dtype=np.uint8))
            dets = remote.detect(frame)
            assert len(dets) == 1 and dets[0].class_name == "object"
            remote.client = None

