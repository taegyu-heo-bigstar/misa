# misa
そして私がLの名前を見る。私はあなたの目になる。 With the Shinigami Eyes, Misa saw L's true name. If you are Kira, get yourself a misa. (A modular video processing engine with local and API-based inference.)


[단일 PC 영상 분석 · Ringo 연동과 공유 Eyes](docs/SINGLE-HOST.ko.md) · [Misa GUI 설계안과 CLI 화면 정의](docs/design/UID.md) · [설계 문서와 다이어그램](docs/README.md)

## v0.0.1 — development preview

Single-stream RTSP processing engine. See [design documents](docs/README.md) and [implementation status](docs/IMPLEMENTATION.md).

### Docker Compose (Linux CPU baseline)

```bash
git clone -b dev https://github.com/taegyu-heo-bigstar/misa.git
cd misa
docker compose up -d mediamtx
```

Publish an H.264 RTSP source before starting the engine. For example, using FFmpeg installed on the host:

```bash
ffmpeg -re -stream_loop -1 -i input.mp4 -an -c:v libx264 -preset ultrafast -tune zerolatency -f rtsp -rtsp_transport tcp rtsp://127.0.0.1:8554/input
```

In a second terminal:

```bash
docker compose --profile engine up --build misa
```

Read processed video with VLC or FFplay:

```bash
ffplay -rtsp_transport tcp rtsp://127.0.0.1:8554/processed
docker compose exec misa tail -n 2 /app/output/metadata.jsonl
```

Stop with `docker compose --profile engine down`. Named volumes retain output. Ports are bound to loopback by default; do not expose unauthenticated MediaMTX to an untrusted network.

### Local development

Python 3.12, GStreamer with GI Python bindings and RTSP/H.264 plugins (see Dockerfile). A venv with system-site-packages is needed for distro-provided GI. For model-independent unit tests:

```bash
python -m pip install -e '.[test]'
pytest -q
misa validate -c configs/default.yaml
```

For runtime, install vision and optional API extras: `python -m pip install -e '.[vision,api]'`. Use a suitable PyTorch build for your device.

### Configuration

Edit [configs/default.yaml](configs/default.yaml). Default: YOLO26n, CPU, ByteTrack, RTSP and JSONL. Weights are not committed; the SDK may download official weights on first use. Use a local model path if needed. Segmentation, image/crop/mask output and SQLite snapshots are optional. JSONL and optional files have no automatic retention yet.

Remote semantic analysis is off by default. Enable only with `semantic.enabled: true` and `semantic.allow_external: true`, select provider/model/key_env, and supply the key in the process environment. For Docker, explicitly pass that environment variable into the container (e.g. add an environment mapping in a local Compose override). Do not commit keys or private input configuration. External API requests send JPEG frames; provider data policies and costs apply. API models are configurable and not validated against live endpoints in this release.

### License

AGPL-3.0. See [LICENSE](LICENSE) and [third-party notes](THIRD_PARTY_NOTICES.md). This is a development preview; see the implementation status before deployment.

See [version management](docs/VERSIONING.md).
