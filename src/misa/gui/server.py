"""Loopback-only workstation. The browser never supplies filesystem paths."""

import asyncio
import json
import os
import shutil
import time
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Literal
from uuid import uuid4

import av
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import Field
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ..config import Strict
from .._product_version import VERSION, ROLES
from ..discovery import advertise, discover
from .jobs import (
    ACTIVE,
    FILES,
    KEYS,
    RESERVE,
    Job,
    Options,
    atomic_write,
    build_engine,
    endpoint,
)
from .video import inspect


@lru_cache(maxsize=1)
def devices():
    available = ["cpu"]
    try:
        import torch
    except ImportError:
        return available
    if torch.cuda.is_available():
        available.append("cuda:0")
    if torch.backends.mps.is_available():
        available.append("mps")
    return available


STATIC = Path(__file__).with_name("static")


class Stream(Strict):
    uri: str = Field(max_length=2048)


def fail(reason, code=400):
    raise HTTPException(code, reason)


def files(folder, record):
    for key, item in record["outputs"].items():
        if not FILES.get(key) or item["status"] != "done":
            continue
        path = folder / FILES[key]
        if path.is_symlink() or not path.exists():
            item["status"] = "missing"
            continue
        paths = path.rglob("*") if key == "images" else [path]
        for output in paths:
            if (
                output.is_file()
                and not output.is_symlink()
                and output.resolve().is_relative_to(folder)
                and (key != "images" or output.suffix in (".jpg", ".png"))
            ):
                yield key, output


def history(root):
    for manifest in root.glob("*/session.json"):
        if manifest.is_symlink() or manifest.parent.is_symlink():
            continue
        try:
            data = json.loads(manifest.read_text(encoding="utf8"))
            if data["folder"] != manifest.parent.name:
                continue
            yield manifest.parent, data
        except (OSError, ValueError, KeyError, TypeError):
            continue


def recover(root):
    for folder, data in history(root):
        if data["state"] not in ACTIVE:
            continue
        for key, item in data["outputs"].items():
            if FILES[key] and (folder / FILES[key]).exists():
                item["status"] = "done"
            else:
                item.update(status="failed", error="비정상 종료로 마무리되지 않았습니다.")
        ok = any(i["status"] == "done" for i in data["outputs"].values())
        data.update(state="partial" if ok else "failed", interrupted=True, error="엔진이 중단됐습니다.")
        atomic_write(folder, data)


def prune(root):
    raw = os.getenv("MISA_GUI_MAX_SESSIONS", "").strip()
    if not raw:
        return
    try:
        limit = int(raw)
    except ValueError:
        return
    if limit < 1:
        return
    completed = [
        (folder, data)
        for folder, data in history(root)
        if data.get("state") not in ACTIVE
    ]
    completed.sort(key=lambda pair: pair[1].get("created", ""), reverse=True)
    for folder, _ in completed[limit:]:
        if not folder.is_symlink() and folder.resolve().is_relative_to(root):
            shutil.rmtree(folder, ignore_errors=True)


def create_app(root="output/gui", factory=build_engine):
    root = Path(root).resolve()
    drafts = {}
    job = None
    lock = asyncio.Lock()

    def discard(token):
        draft = drafts.pop(token, None)
        if draft and isinstance(draft[0], Path):
            draft[0].unlink(missing_ok=True)

    def expire():
        for token, (_, _, when) in list(drafts.items()):
            if time.monotonic() - when > 3600:
                discard(token)

    async def cleanup():
        while True:
            await asyncio.sleep(60)
            expire()

    @asynccontextmanager
    async def lifespan(app):
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        # One process owns the drafts and crash recovery for this storage root.
        with (root / ".owner").open("a") as owner:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(owner.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
            for path in root.glob(".upload-*.mp4"):
                path.unlink()
            recover(root)
            prune(root)
            cleaner = asyncio.create_task(cleanup())
            try:
                with advertise("misa", VERSION, ROLES["misa-cli"]["ringo.rtsp"]):
                    yield
            finally:
                cleaner.cancel()
                if job and job.thread.is_alive():
                    job.stop.set()
                    await run_in_threadpool(job.thread.join)
                for token in list(drafts):
                    discard(token)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        # Pydantic's default response echoes inputs, including stream credentials.
        field = str(exc.errors()[0]["loc"][-1])
        label = {
            "name": "작업 이름",
            "confidence": "최소 신뢰도",
            "uri": "스트림 주소",
            "outputs": "출력 항목",
            "buffer": "추적 버퍼",
            "api_model": "API 모델",
            "semantic_base_url": "로컬 VLM 주소",
        }.get(field, "입력 및 출력 설정")
        return JSONResponse({"detail": label + "을 확인하세요."}, 422)

    @app.middleware("http")
    async def local(request, call_next):
        origin = request.headers.get("origin")
        if request.url.path.startswith("/api/") and (
            (origin and origin != f"http://{request.headers.get('host')}")
            or request.headers.get("sec-fetch-site") in ("cross-site", "same-site")
            or (request.method != "GET" and request.headers.get("x-misa") != "1")
        ):
            return JSONResponse({"detail": "로컬 GUI에서 요청하세요."}, 403)
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; "
                "frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            }
        )
        return response

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC))

    @app.post("/api/discovery")
    def find_ringo():
        import socket

        result = discover("ringo")
        for row in result["items"]:
            ip = row.pop("address")
            # Only a unique Docker alias matching the actual UDP source is usable.
            # No URI, credentials, or port are accepted from discovery packets.
            row["uri"] = None
            if not row["compatible"] or row["contract"] != ROLES["misa-cli"]["ringo.rtsp"]:
                continue
            try:
                addresses = socket.gethostbyname_ex(row["id"])[2]
            except OSError:
                continue
            if set(addresses) == {ip}:
                row["uri"] = f"rtsp://{row['id']}:8554/live/camera-1"
        return result

    @app.get("/api/devices")
    def available_devices():
        return devices()

    @app.get("/api/state")
    def state(after: str = ""):
        current = job
        return {
            "job": current.snapshot(after) if current else None,
            "free": shutil.disk_usage(root).free,
            "keys": {k: bool(os.getenv(v)) for k, v in KEYS.items()},
        }

    def ready():
        expire()
        if job and job.thread.is_alive():
            fail("진행 중인 분석을 먼저 종료하세요.", 409)

    async def register(token, value):
        try:
            info = await run_in_threadpool(inspect, value)
        except (
            ValueError,
            OSError,
            RuntimeError,
            OverflowError,
            StopIteration,
            av.error.FFmpegError,
            IndexError,
        ):
            fail(
                "H.264 MP4 파일과 재생 길이를 확인하세요."
                if isinstance(value, Path)
                else "연결 실패 · RTSP 주소, 인증 정보, H.264 송출 상태를 확인하세요."
            )
        preview = info.pop("preview")
        drafts[token] = (value, info, time.monotonic())
        return dict(token=token, preview=preview, **info)

    @app.post("/api/upload")
    async def upload(request: Request):
        ready()
        token = uuid4().hex
        path = root / (".upload-" + token + ".mp4")
        try:
            length = int(request.headers.get("content-length", 0))
            if length < 1 or length + RESERVE > shutil.disk_usage(root).free:
                fail("파일 크기와 엔진의 남은 공간을 확인하세요.")
            with path.open("xb") as f:
                async for chunk in request.stream():
                    if f.tell() + len(chunk) > length:
                        fail("전송 크기가 일치하지 않습니다.")
                    await run_in_threadpool(f.write, chunk)
                if f.tell() != length:
                    fail("복사가 중단됐습니다.")
            return await register(token, path)
        except OSError:
            fail("임시 파일을 만들 수 없습니다. 저장 공간과 권한을 확인하세요.")
        finally:
            if token not in drafts:
                path.unlink(missing_ok=True)

    @app.post("/api/stream")
    async def probe(data: Stream):
        ready()
        try:
            endpoint(data.uri)
        except ValueError:
            fail("RTSP 또는 RTSPS 주소와 경로를 확인하세요.")
        return await register(uuid4().hex, data.uri)

    @app.delete("/api/input/{token}")
    async def remove(token: str):
        discard(token)
        return {"ok": True}

    @app.post("/api/start")
    async def start(settings: Options):
        nonlocal job
        async with lock:
            ready()
            if settings.token not in drafts:
                fail("입력 검사가 만료됐습니다. 입력을 다시 선택하세요.")
            value, info, _ = drafts[settings.token]
            if settings.device != "cpu" and settings.device not in await run_in_threadpool(devices):
                fail("사용할 수 없는 장치입니다. CPU를 선택하세요.")
            if settings.semantic in KEYS and not os.getenv(KEYS[settings.semantic]):
                fail("선택한 공급자의 API 키가 설정되지 않았습니다.")
            if (
                "rtsp" in settings.outputs
                and isinstance(value, str)
                and endpoint(value) == endpoint(settings.destination)
            ):
                fail("입력과 송출 주소가 같습니다.")
            if "mp4" in settings.outputs or "rtsp" in settings.outputs:
                if info["width"] % 2 or info["height"] % 2:
                    fail("H.264 출력은 가로와 세로가 짝수여야 합니다.")
                try:
                    av.Codec("libx264", "w")
                except (ValueError, av.error.FFmpegError):
                    fail("libx264 인코더를 설치하세요.")
            if shutil.disk_usage(root).free < RESERVE:
                fail("저장 공간이 부족합니다.")
            prune(root)
            try:
                new = Job(root, value, info, settings, factory)
            except OSError:
                fail("출력 폴더를 만들 수 없습니다. 쓰기 권한을 확인하세요.")
            drafts.pop(settings.token)
            job = new
            new.thread.start()
            return {"id": new.uid.hex}

    @app.post("/api/jobs/{uid}/{action}")
    async def control(uid: str, action: Literal["stop", "resume", "pause"]):
        current = job
        if not current or current.uid.hex != uid:
            fail("작업을 찾지 못했습니다.", 404)
        try:
            current.control(action)
        except ValueError:
            fail("현재 상태에서 사용할 수 없는 동작입니다.", 409)
        return {"ok": True}

    @app.get("/api/preview/{uid}/{kind}.jpg")
    def preview_frame(uid: str, kind: Literal["original", "processed"], f: str = ""):
        current = job
        if not current or current.uid.hex != uid:
            fail("미리보기를 찾지 못했습니다.", 404)
        data = current.preview_image(kind, f)
        if data is None:
            fail("아직 표시할 프레임이 없습니다.", 404)
        return Response(content=data, media_type="image/jpeg")

    @app.get("/api/history")
    def results():
        rows = [data for _, data in history(root)]
        return sorted(rows, key=lambda x: x["created"], reverse=True)

    def find(uid):
        for folder, record in history(root):
            if record["id"] == uid and record["state"] not in ACTIVE:
                return folder, record
        fail("완료된 작업을 찾을 수 없습니다.", 404)

    @app.get("/api/results/{uid}")
    def result(uid: str):
        folder, record = find(uid)
        record["files"] = [
            {"kind": k, "name": p.name, "size": p.stat().st_size, "path": p.relative_to(folder).as_posix()}
            for k, p in files(folder, record)
        ]
        return record

    @app.delete("/api/results/{uid}")
    def delete_result(uid: str):
        nonlocal job
        folder, _ = find(uid)
        if folder.is_symlink() or not folder.resolve().is_relative_to(root):
            fail("삭제할 수 없는 경로입니다.", 403)
        try:
            shutil.rmtree(folder)
        except OSError:
            fail("결과 폴더를 삭제하지 못했습니다.", 500)
        if job and job.uid.hex == uid:
            job = None
        return {"ok": True}

    @app.get("/api/files/{uid}/{name:path}")
    def download(uid: str, name: str, view: bool = False):
        folder, data = find(uid)
        for key, path in files(folder, data):
            if path.relative_to(folder).as_posix() == name:
                inline = view and key in {"mp4", "images"}
                return FileResponse(
                    path, filename=path.name, content_disposition_type="inline" if inline else "attachment"
                )
        fail("파일이 없거나 저장이 완료되지 않았습니다.", 404)

    return app
