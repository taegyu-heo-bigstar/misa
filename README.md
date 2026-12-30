# misa

[Ringo 전용 RTSP와 자동 탐색](docs/DISCOVERY.ko.md) · 동일 PC에서 선택적으로 사용하는 UDP 탐색
そして私がLの名前を見る。私はあなたの目になる。 With the Shinigami Eyes, Misa saw L's true name. If you are Kira, get yourself a misa. (A modular video processing engine with local and API-based inference.)


[단일 PC 영상 분석 · Ringo 연동과 공유 Eyes](docs/SINGLE-HOST.ko.md) · [Misa GUI와 CLI 화면 정의](docs/design/UID.md) · [설계 문서와 다이어그램](docs/README.md)

## v0.0.2 — development preview

Single-input video analysis with a local web GUI for MP4 and RTSP, and an RTSP engine CLI. See [design documents](docs/README.md) and [implementation status](docs/IMPLEMENTATION.md).

### 사용 예시 (Usage Example)

아래 예시는 퍼블릭 도메인([CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)) 도로 교통 시퀀스(`rush_hour_1080p25`)에 Misa의 **단일 패스 YOLO-Seg(`yolo26n-seg.pt`) + ByteTrack 객체 추적**을 실제로 실행한 결과입니다.

![Misa YOLO-Seg + ByteTrack 실시간 분석 예시](docs/assets/demo-tracking.gif)

**원본 vs 분석 결과 비교** (바운딩 박스 · 분류/신뢰도 · ByteTrack 추적 `#ID` · 1:1 연결 분리 윤곽):

![원본 및 Misa 분석 결과 비교](docs/assets/demo-before-after.png)

**Misa 로컬 웹 GUI** (`misa gui`, `http://127.0.0.1:8765`):

![Misa 로컬 웹 GUI 화면](docs/assets/gui-setup.png)

> 샘플 영상 출처 및 라이선스 상세: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) (`Video_Codec_Test_rush_hour_1080p25.y4m.webm`, CC0 1.0 Universal Public Domain Dedication).

### Misa 자체 GUI 실행

저장소 루트에서 다음 명령을 실행하고 같은 PC에서 [Misa 열기](http://127.0.0.1:8765)를 선택한다.

```bash
docker compose --profile gui up --build misa-gui
```

- **파일 분석** · 영상 파일 탭에서 H.264 MP4 한 개를 선택한다. 첫 프레임을 확인하고 분석 설정과 출력 설정을 거쳐 시작한다. 기본 출력은 무음 MP4와 JSONL이다.
- **라이브 분석** · 실시간 스트림 탭에서 RTSP 주소를 검사한다. Compose 예제를 쓸 경우 별도로 `docker compose up -d mediamtx`를 실행하고 아래 FFmpeg 예제로 입력을 보낸 뒤 GUI에 `rtsp://mediamtx:8554/input`을 입력한다. 영상 녹화와 재송출은 각각 선택한다. 라이브 기본 출력은 JSONL이다.
- **결과** · 완료한 파일은 결과 보관함에서 재생하거나 내려받는다. 원본 사본은 작업 후 삭제하고 결과는 `misa-output` 볼륨의 `/app/output/gui` 아래에 유지한다. 종료 명령은 `docker compose --profile gui down`이다. 볼륨을 삭제하면 결과도 사라진다.
- **로컬 설치** · Python 3.12 환경에서 장치에 맞는 PyTorch를 준비하고 `python -m pip install '.[gui,vision]'` 후 `misa gui`를 실행한다. GUI의 파일 및 스트림 입출력에는 PyAV를 사용한다. 모델은 `models/`에서 우선 찾으며 없으면 첫 실행 시 Ultralytics가 공식 가중치를 다운로드할 수 있다. 서버와 영상 자료는 신뢰하는 PC에서만 사용한다.

[화면별 사용법과 현재 제약](docs/design/UID.md) · [검증 범위](docs/IMPLEMENTATION.md)

### CLI via Docker Compose (Linux CPU baseline)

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
python -m pip install -e '.[test,eyes,gui]'
pytest -q
misa validate -c configs/default.yaml
```

For runtime, install vision and optional API extras: `python -m pip install -e '.[vision,api]'`. Use a suitable PyTorch build for your device.

### Configuration

For CLI runs edit [configs/default.yaml](configs/default.yaml). Default: YOLO26n, CPU, ByteTrack, RTSP and JSONL. Weights are not committed; the SDK may download official weights on first use. Use a local model path if needed. Segmentation, image/crop/mask output and SQLite snapshots are optional. JSONL and optional files have no automatic retention yet.

Remote semantic analysis is off by default. Enable only with `semantic.enabled: true` and `semantic.allow_external: true`, select provider/model/key_env, and supply the key in the process environment. For Docker, explicitly pass that environment variable into the container (e.g. add an environment mapping in a local Compose override). Do not commit keys or private input configuration. External API requests send JPEG frames; provider data policies and costs apply. API models are configurable and not validated against live endpoints in this release.

### License

AGPL-3.0. See [LICENSE](LICENSE) and [third-party notes](THIRD_PARTY_NOTICES.md). This is a development preview; see the implementation status before deployment.

See [version management](docs/VERSIONING.md).
