"""Opt-in Watari configuration and heartbeat. Standalone mode is unchanged."""
import hashlib
import json
import logging
import os
import re
import time
from pathlib import Path
from urllib.parse import quote

ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,62}$")
MARKER=Path("/tmp/misa-managed-health.json")

def apply_managed_config(config):
    path=os.getenv("MISA_MANAGED_CONFIG")
    if not path:
        return config,None
    MARKER.unlink(missing_ok=True)
    raw=Path(path).read_bytes()
    if len(raw)>65536:
        raise ValueError("configuration too large")
    data=json.loads(raw)
    if set(data)!={"ringo_id","video_url","eyes_id"} or bool(data["ringo_id"])==bool(data["video_url"]):
        raise ValueError("exactly one configured video source is required")
    if not isinstance(data["eyes_id"],str) or not ID.fullmatch(data["eyes_id"]):
        raise ValueError("invalid Eyes alias")
    if data["ringo_id"]:
        if not ID.fullmatch(data["ringo_id"]):
            raise ValueError("invalid Ringo alias")
        user=os.environ["RINGO_RTSP_USER"]
        password=os.environ["RINGO_RTSP_PASSWORD"]
        if len(password)<32:
            raise ValueError("RTSP password too short")
        uri=f"rtsp://{quote(user,safe='')}:{quote(password,safe='')}@{data['ringo_id']}:8554/live/camera-1"
    else:
        uri=data["video_url"]
    payload=config.model_dump()
    payload["input"]["uri"]=uri
    payload["vision"]["remote_url"]=f"http://{data['eyes_id']}:8000"
    payload["segmentation"]["enabled"]=False
    from .config import Config
    cfg=Config.model_validate(payload)
    fp=hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
    return cfg,fp

def publish_health(fingerprint):
    tmp=MARKER.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps({"fingerprint":fingerprint,"at":time.time()}))
        tmp.replace(MARKER)
    except OSError:
        # A telemetry failure must not stop the output worker.
        clear_health()
        logging.getLogger(__name__).warning("managed health unavailable")

def clear_health():
    try:
        MARKER.unlink(missing_ok=True)
    except OSError:
        logging.getLogger(__name__).warning("managed health marker cleanup failed")

def health():
    try:
        value=json.loads(MARKER.read_text())
        if time.time()-value["at"]>10:
            return 1
        print(value["fingerprint"])
        return 0
    except (OSError,ValueError,KeyError):
        return 1

if __name__=="__main__":
    raise SystemExit(health())
