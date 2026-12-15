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
    _uri = field_validator("uri")(rtsp)


class VisionConfig(Strict):
    remote_url: str | None = None
    remote_token_env: str = "MISA_EYES_TOKEN"
    model: str = "yolo26n.pt"
    device: str = "cpu"
    confidence: float = Field(0.15, ge=0.1, le=1)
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


class SemanticConfig(Strict):
    enabled: bool = False
    allow_external: bool = False
    provider: Literal["openai", "gemini"] = "openai"
    model: str = Field("gpt-4.1-mini", pattern=r"^[A-Za-z0-9._-]+$")
    key_env: str = Field("OPENAI_API_KEY", pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    prompt: str = "Describe visible objects and activities. Do not identify people."
    interval_seconds: float = Field(5, gt=0)
    ttl_seconds: float = Field(15, gt=0, le=120)
    timeout_seconds: float = Field(10, gt=0, le=30)
    queue_size: int = Field(1, ge=1, le=4)

    @model_validator(mode="after")
    def permission(self):
        if self.enabled and not self.allow_external:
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
