"""TryAnything gpu_service (ADR-015). Runs on our own server; Django is its only client.

Every request is signed: X-GPU-Timestamp (unix seconds, ±300 s) and X-GPU-Signature = HMAC-SHA256 of
"<timestamp>.<raw body>" with GPU_SHARED_SECRET. Inputs arrive as signed GET URLs and results go to signed PUT
URLs, so this service holds no database or storage credentials and keeps no files.
"""

import hashlib
import hmac
import os
import time
import urllib.request

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, HttpUrl

from .runners import RunnerUnavailable, build

MAX_INPUT_BYTES = int(os.environ.get("GPU_MAX_INPUT_BYTES", str(20 * 1024 * 1024)))
CLOCK_SKEW = 300
app = FastAPI(title="TryAnything GPU service", docs_url=None, redoc_url=None, openapi_url=None)
RUNNERS = build()


def _secret() -> bytes:
    secret = os.environ.get("GPU_SHARED_SECRET", "")
    if len(secret) < 32:
        raise HTTPException(503, "GPU_SHARED_SECRET is not set (32+ characters)")
    return secret.encode()


@app.middleware("http")
async def verify_signature(request: Request, call_next):
    body = await request.body()
    stamp = request.headers.get("X-GPU-Timestamp", "")
    given = request.headers.get("X-GPU-Signature", "")
    try:
        secret = _secret()
    except HTTPException as error:
        return _json(error.status_code, {"detail": error.detail})
    if not stamp.isdigit() or abs(time.time() - int(stamp)) > CLOCK_SKEW:
        return _json(401, {"detail": "stale or missing timestamp"})
    expected = hmac.new(secret, stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(given, expected):
        return _json(401, {"detail": "bad signature"})
    return await call_next(request)


def _json(status: int, payload: dict) -> JSONResponse:
    return JSONResponse(payload, status_code=status)


class Target(BaseModel):
    url: HttpUrl
    content_type: str = ""


class SingleInput(BaseModel):
    input_url: HttpUrl
    output: Target
    seed: int = 0


class VtonInput(BaseModel):
    person_url: HttpUrl
    garment_url: HttpUrl
    garment_type: str
    output: Target


def fetch(url: str) -> bytes:
    if not url.startswith(("https://", "http://")):
        raise HTTPException(400, "bad input url")
    with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310 - URL signed by our Django side
        data = response.read(MAX_INPUT_BYTES + 1)
    if len(data) > MAX_INPUT_BYTES:
        raise HTTPException(413, "input too large")
    return data


def put(target: Target, data: bytes, content_type: str) -> None:
    request = urllib.request.Request(str(target.url), data=data, method="PUT",  # noqa: S310
                                     headers={"Content-Type": target.content_type or content_type})  # fmt: skip
    with urllib.request.urlopen(request, timeout=120):  # noqa: S310
        pass


async def _run(purpose: str, image_url: str, target: Target, **options) -> dict:
    runner = RUNNERS[purpose]
    try:
        image = await run_in_threadpool(fetch, image_url)
        output = await run_in_threadpool(runner.run, image, **options)
        await run_in_threadpool(put, target, output.data, output.content_type)
    except RunnerUnavailable as error:
        raise HTTPException(503, str(error)) from error
    info = runner.info()
    return {"model": info["name"], "model_version": info["version"], "checksum": info["checksum"],
            "gpu_seconds": round(output.gpu_seconds, 2)}  # fmt: skip


@app.post("/v1/bg-remove")
async def bg_remove(payload: SingleInput) -> dict:
    return await _run("BG_REMOVAL", str(payload.input_url), payload.output)


@app.post("/v1/image-to-3d")
async def image_to_3d(payload: SingleInput) -> dict:
    return await _run("IMAGE_TO_3D", str(payload.input_url), payload.output, seed=payload.seed)


@app.post("/v1/vton")
async def vton(payload: VtonInput) -> dict:
    return await _run("VTON", str(payload.person_url), payload.output, garment_url=str(payload.garment_url),
                      garment_type=payload.garment_type)  # fmt: skip


@app.api_route("/healthz", methods=["GET", "POST"])
async def healthz() -> dict:
    return {"ok": True, "models": [runner.info() for runner in RUNNERS.values()]}
