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
