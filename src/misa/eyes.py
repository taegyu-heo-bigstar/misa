"""Single-worker bounded FIFO inference service (private network only)."""
import asyncio
from contextlib import asynccontextmanager
import hmac
import os
import queue
import threading
import time
from concurrent.futures import Future,TimeoutError
from uuid import uuid4

import numpy as np
from fastapi import FastAPI, HTTPException, Request
from .config import load_config
from .version import VERSION, metadata
from .domain import Frame
from .providers import UltralyticsMisa
from .shared_inference import MAX_BYTES, MAX_PIXELS

class EyesQueue:
    def __init__(self,provider,capacity=16,queue_wait=0.5):
        self.provider=provider
        self.queue=queue.Queue(capacity)
        self.wait=queue_wait
        self.pending=set()
        self.lock=threading.Lock()
        self.closed=threading.Event()
        self.worker=threading.Thread(target=self.work,daemon=True)

    def start(self):
        self.provider.initialize()
        self.worker.start()

    def submit(self,client_id,frame):
        future=Future()
        with self.lock:
            if self.closed.is_set() or client_id in self.pending:
                raise HTTPException(429,"one in-flight request per client")
            self.pending.add(client_id)
            try:
                self.queue.put_nowait((client_id,frame,future,time.monotonic()+self.wait))
            except queue.Full:
                self.pending.remove(client_id)
                raise HTTPException(429,"queue full")
        return future

    def work(self):
        while not self.closed.is_set():
            try:
                cid,frame,future,deadline=self.queue.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                if not future.set_running_or_notify_cancel():
                    continue
                if time.monotonic()>deadline:
                    future.set_exception(HTTPException(504,"queue wait expired"))
                else:
                    future.set_result(self.provider.detect(frame))
            except Exception:
                if not future.done():
                    future.set_exception(HTTPException(503,"inference failed"))
            finally:
                with self.lock:
                    self.pending.discard(cid)
                self.queue.task_done()

    def close(self):
        self.closed.set()
        self.worker.join(timeout=5)
        if not self.worker.is_alive():
            self.provider.shutdown()

def create_app(provider,model,token,capacity=16):
    if len(token)<32:
        raise ValueError("Eyes token must be at least 32 chars")
    q=EyesQueue(provider,capacity)
    @asynccontextmanager
    async def lifespan(app):
        await asyncio.to_thread(q.start)
        try:
            yield
        finally:
            await asyncio.to_thread(q.close)
    app=FastAPI(title="Shinigami Eyes",version=VERSION,lifespan=lifespan)
    def auth(request):
        if not hmac.compare_digest(request.headers.get("authorization",""),"Bearer "+token):
            raise HTTPException(403,"forbidden")
    @app.get("/version")
    def version(request:Request):
        auth(request)
        return metadata("shinigami-eyes")
    @app.get("/health")
    def health():
        return {"status":"ok" if q.worker.is_alive() else "unavailable"}
    @app.get("/models")
    def models(request:Request):
        auth(request)
        return {"model":model}
    @app.get("/metrics")
    def metrics(request:Request):
        auth(request)
        return {"queue_depth":q.queue.qsize(),"queue_capacity":q.queue.maxsize}
    @app.post("/infer")
    async def infer(request:Request):
        auth(request)
        try:
            width=int(request.headers["x-width"])
            height=int(request.headers["x-height"])
            cid=request.headers["x-client-id"]
            rid=request.headers["x-request-id"]
            if (not 0<width<=4096 or not 0<height<=4096 or width*height>MAX_PIXELS
                    or not 0<len(cid)<=128 or not 0<len(rid)<=128 or width*height*3>MAX_BYTES):
                raise ValueError()
        except (KeyError,ValueError):
            raise HTTPException(422,"invalid frame metadata")
        content_type=request.headers.get("content-type","application/octet-stream").split(";")[0].strip().lower()
        if content_type not in ("","application/octet-stream","image/jpeg"):
            raise HTTPException(415,"unsupported media type")
        limit=MAX_BYTES if content_type=="image/jpeg" else width*height*3
        data=bytearray()
        async for chunk in request.stream():
            if len(data)+len(chunk)>limit:
                raise HTTPException(413,"frame too large")
            data.extend(chunk)
        if content_type=="image/jpeg":
            if not data:
                raise HTTPException(422,"empty jpeg frame")
            import cv2
            image=cv2.imdecode(np.frombuffer(data,dtype=np.uint8),cv2.IMREAD_COLOR)
            if image is None or image.shape!=(height,width,3):
                raise HTTPException(422,"invalid jpeg frame")
        else:
            if len(data)!=width*height*3:
                raise HTTPException(422,"frame length mismatch")
            image=np.frombuffer(data,dtype=np.uint8).reshape(height,width,3)
        frame=Frame(uuid4(),0,image)
        future=q.submit(cid,frame)
        try:
            result=await asyncio.wait_for(asyncio.shield(asyncio.wrap_future(future)),timeout=2.5)
        except asyncio.TimeoutError:
            future.cancel()
            raise HTTPException(504,"inference deadline exceeded")
        return {"request_id":rid,"detections":[{"box":d.box,"class_id":d.class_id,
                 "class_name":d.class_name,"confidence":d.confidence} for d in result]}
    return app

def main():
    cfg=load_config(os.getenv("MISA_EYES_CONFIG","configs/default.yaml"))
    return create_app(UltralyticsMisa(cfg.vision),cfg.vision.model,os.environ["MISA_EYES_TOKEN"])
