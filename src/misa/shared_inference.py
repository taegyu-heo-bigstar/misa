"""Internal, authenticated detection provider; tracking remains per Misa."""
import os
import re
import uuid
import numpy as np
from .domain import Detection,ShinigamiEye
from .providers import DetectionMisa
from ._product_version import ROLES

MAX_PIXELS=4096*2160
MAX_BYTES=MAX_PIXELS*3

def eyes_contract_state(info):
    """Discovery is advisory. Only compare valid declarations from an Eyes service."""
    if (not isinstance(info, dict) or type(info.get("schema_version")) is not int
            or info["schema_version"] != 1 or info.get("project") != "misa"
            or info.get("component") != "shinigami-eyes"):
        return "UNKNOWN"
    contracts = info.get("contracts")
    version = contracts.get("misa.eyes-http") if isinstance(contracts, dict) else None
    if not isinstance(version, str) or not re.fullmatch(r"[1-9][0-9]{0,5}", version):
        return "UNKNOWN"
    expected = ROLES["misa-cli"]["misa.eyes-http"]
    return "DECLARED_MATCH" if version == expected else "DECLARED_MISMATCH"

class InferenceUnavailable(RuntimeError):
    pass

class RemoteDetectionMisa(DetectionMisa):
    def __init__(self,config):
        self.config=config
        self.client=None
        self._eye=ShinigamiEye(config.model,"shinigami-eyes")
        self.client_id=uuid.uuid4().hex

    @property
    def eye(self):
        return self._eye

    def initialize(self):
        import httpx
        from urllib.parse import urlsplit
        url=urlsplit(self.config.remote_url)
        if url.scheme not in ("http","https") or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("invalid Eyes URL")
        token=os.environ.get(self.config.remote_token_env,"")
        if len(token)<32:
            raise ValueError("Eyes token is required")
        self.client=httpx.Client(base_url=self.config.remote_url.rstrip("/"),timeout=3.0,
            trust_env=False,headers={"Authorization":"Bearer "+token})
        try:
            resp=self.client.get("/models")
            resp.raise_for_status()
            model=resp.json()["model"]
            if model!=self.config.model:
                raise ValueError("Eyes model differs from requested model")
            # Additive discovery: legacy Eyes/timeout does not disable valid inference.
            import logging
            self.remote_version_state = "UNKNOWN"
            try:
                v = self.client.get("/version")
                if v.status_code == 200:
                    self.remote_version_state = eyes_contract_state(v.json())
            except (httpx.HTTPError, ValueError):
                pass
            if self.remote_version_state != "DECLARED_MATCH":
                logging.getLogger(__name__).warning("Eyes version contract: %s", self.remote_version_state)
        except Exception:
            self.shutdown()
            raise

    def detect(self,frame):
        import httpx
        a=np.ascontiguousarray(frame.data)
        if (a.ndim!=3 or a.shape[2]!=3 or a.dtype!=np.uint8
                or a.shape[0]*a.shape[1]>MAX_PIXELS or a.nbytes>MAX_BYTES):
            raise InferenceUnavailable("unsupported frame")
        request_id=uuid.uuid4().hex
        encoding=getattr(self.config,"remote_encoding","raw")
        if encoding=="jpeg":
            import cv2
            quality=getattr(self.config,"remote_jpeg_quality",85)
            ok,encoded=cv2.imencode(".jpg",a,[cv2.IMWRITE_JPEG_QUALITY,int(quality)])
            if not ok:
                raise InferenceUnavailable("JPEG encoding failed")
            payload=encoded.tobytes()
            content_type="image/jpeg"
        else:
            payload=a.tobytes()
            content_type="application/octet-stream"
        try:
            r=self.client.post("/infer",content=payload,headers={
                "X-Request-ID":request_id,"X-Client-ID":self.client_id,
                "X-Width":str(a.shape[1]),"X-Height":str(a.shape[0]),"Content-Type":content_type})
            if r.status_code in (429,503,504):
                raise InferenceUnavailable("Eyes busy or unavailable")
            r.raise_for_status()
            data=r.json()
            if data["request_id"]!=request_id:
                raise InferenceUnavailable("request mismatch")
            return [Detection(tuple(x["box"]),int(x["class_id"]),str(x["class_name"]),float(x["confidence"]))
                    for x in data["detections"]]
        except (httpx.HTTPError,ValueError,KeyError,TypeError) as exc:
            raise InferenceUnavailable("Eyes request failed") from exc

    def shutdown(self):
        if self.client:
            self.client.close()
            self.client=None
