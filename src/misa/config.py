"""Validated YAML configuration."""
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def rtsp(value: str) -> str:
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {"rtsp", "rtsps"} or not parsed.hostname:
            raise ValueError
        _ = parsed.port
    except ValueError:
        raise ValueError("expected valid RTSP URI") from None
    if any(ord(c) < 32 for c in value):
        raise ValueError("control characters in URI")
    return value


class InputConfig(Strict):
    uri: str = "rtsp://mediamtx:8554/input"
    latency_ms: int = Field(100, ge=0, le=10000)
    timeout_seconds: float = Field(10, gt=0, le=120)
    reconnect_attempts: int = Field(5, ge=0, le=1000)
    reconnect_initial_delay: float = Field(1.0, gt=0, le=60)
    reconnect_max_delay: float = Field(15.0, gt=0, le=300)
    _uri = field_validator("uri")(rtsp)

    @model_validator(mode="after")
    def valid_reconnect(self):
        if self.reconnect_max_delay < self.reconnect_initial_delay:
            raise ValueError("reconnect_max_delay must be >= reconnect_initial_delay")
        return self


class VisionConfig(Strict):
    remote_url: str | None = None
    remote_token_env: str = "MISA_EYES_TOKEN"
    remote_encoding: Literal["raw", "jpeg"] = "raw"
    remote_jpeg_quality: int = Field(85, ge=1, le=100)
    model: str = "yolo26n.pt"
    device: str = "cpu"
    confidence: float = Field(0.15, ge=0, le=1)
    image_size: int = Field(640, ge=32, le=4096)
    tracking: bool = True
    track_buffer: int = Field(30, ge=1, le=300)


class OutputConfig(Strict):
    uri: str | None = "rtsp://mediamtx:8554/processed"
    metadata: str | None = "output/metadata.jsonl"
    image_dir: str | None = None
    image_interval_seconds: float = Field(5, gt=0)
    sqlite_path: str | None = None
    fps: int = Field(15, ge=1, le=120)
    queue_size: int = Field(2, ge=1, le=128)

    @field_validator("uri")
    @classmethod
    def valid_uri(cls, value):
        return rtsp(value) if value is not None else None


class SegmentationConfig(Strict):
    enabled: bool = False
    model: str = "yolo26n-seg.pt"
    device: str = "cpu"
    confidence: float = Field(0.25, ge=0, le=1)
    image_size: int = Field(640, ge=32, le=4096)


def http_url(value: str) -> str:
    try:
        parsed = urlsplit(value)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username or parsed.password or parsed.query or parsed.fragment):
            raise ValueError
        _ = parsed.port
    except ValueError:
        raise ValueError("expected valid HTTP(S) URL without credentials") from None
    if any(ord(c) < 32 for c in value):
        raise ValueError("control characters in URL")
    return value


def is_loopback_url(value: str | None) -> bool:
    if not value:
        return False
    host = (urlsplit(value).hostname or "").lower()
    return host in {"127.0.0.1", "localhost", "::1"}


class SemanticConfig(Strict):
    enabled: bool = False
    allow_external: bool = False
    provider: Literal["openai", "gemini", "local"] = "openai"
    base_url: str | None = None
    model: str = Field("gpt-4.1-mini", pattern=r"^[A-Za-z0-9._:/-]+$")
    key_env: str = Field("OPENAI_API_KEY", pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    prompt: str = "Describe visible objects and activities. Do not identify people."
    interval_seconds: float = Field(5, gt=0)
    ttl_seconds: float = Field(15, gt=0, le=120)
    timeout_seconds: float = Field(10, gt=0, le=30)
    queue_size: int = Field(1, ge=1, le=4)

    @field_validator("base_url")
    @classmethod
    def valid_base_url(cls, value):
        return http_url(value) if value is not None else None

    @model_validator(mode="after")
    def permission(self):
        if self.provider == "local":
            if self.enabled and not self.base_url:
                raise ValueError("local semantic provider requires base_url")
            if self.enabled and not is_loopback_url(self.base_url) and not self.allow_external:
                raise ValueError("non-loopback semantic endpoint requires explicit allow_external")
        elif self.enabled and not self.allow_external:
            raise ValueError("semantic API requires explicit allow_external")
        return self


class Config(Strict):
    input: InputConfig = Field(default_factory=InputConfig)
    vision: VisionConfig = Field(default_factory=VisionConfig)
    output: OutputConfig = Field(default_factory=OutputConfig)
    segmentation: SegmentationConfig = Field(default_factory=SegmentationConfig)
    semantic: SemanticConfig = Field(default_factory=SemanticConfig)
    frame_queue_size: int = Field(2, ge=1, le=128)

    @model_validator(mode="after")
    def validate_routes(self):
        if self.output.uri == self.input.uri:
            raise ValueError("input and output URI must differ")
        if all(x is None for x in (self.output.uri, self.output.metadata, self.output.image_dir, self.output.sqlite_path)):
            raise ValueError("at least one output required")
        return self


def load_config(path: str | Path) -> Config:
    with Path(path).open(encoding="utf-8") as stream:
        return Config.model_validate(yaml.safe_load(stream) or {})
