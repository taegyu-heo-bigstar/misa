# MISA-TER — Technology Evaluation Report

Version: 0.0.1 | Status: Draft (reconstructed)

## 1. 기준
개인 개발 및 공개 GitHub 배포, 단일 스트림, 교체 가능한 로컬/API 추론, 실시간 경로의 지연 관리, 개발 및 유지보수 비용. 기존 ringo/졸업작품 기술을 자동 채택하지 않는다.

## 2. 선정안
| 영역 | 기본 선정/권장 | 비교 및 확장 후보 |
|---|---|---|
| OS/언어 | Linux x86_64, Ubuntu 24.04 후보, Python 3.12 | 실제 지원 버전 미확정 |
| 미디어 서버 | MediaMTX (사용 방향 확정) | — |
| 입출력 | RTSP/H.264, GStreamer appsink/appsrc | PyAV 대체 검토, FFmpeg 시험 |
| 프레임 처리 | NumPy, OpenCV | — |
| 객체 탐지 | Ultralytics YOLO26 우선 | YOLOX, RT-DETR |
| 추적 | ByteTrack | BoT-SORT, OC-SORT |
| 세그멘테이션 | YOLO26-Seg 실시간, SAM 2.1 정밀 분리 | RF-DETR-Seg, SAM 3 검토 |
| 로컬 의미론 | Qwen3-VL-2B 후보, Transformers/PyTorch | 4B/8B 비교 |
| API 의미론 | OpenAI, Gemini | Custom API |
| 런타임 | ONNX Runtime 범용 최적화, PyTorch/Ultralytics 모델별 실행 | TensorRT 후보 |
| 실행 모델 | asyncio, 제한 큐, 필요 시 스레드/워커 | 초기 순차, DAG 확장 |
| 구성 | YAML, Pydantic | — |
| 제어 | CLI 우선 | FastAPI |
| 출력 | RTSP, JSON, JPEG/PNG | WebSocket |
| 저장 | SQLite 및 파일 시스템(선택) | — |
| 개발 | uv, pytest, Docker Compose | — |
| 라이선스 | AGPL-3.0 (저장소 LICENSE 확인) | MIT/Apache-2.0 독립 구성 검토 가능 |

## 3. 주요 결정 및 근거
- MediaMTX는 게시/구독 경계를 제공하고 GStreamer가 디코딩/인코딩을 담당한다.
- 이전 YOLOX 추천은 허용적 라이선스를 고려한 것이었다. 개인용 공개 배포 및 AGPL 채택 방향에서 Ultralytics의 통합 기능과 개발 편의성을 우선한다. 정확도/속도 우위는 검증하지 않았다.
- ByteTrack은 탐지 결과 기반 추적; 모델 기반 추론과 추적 인터페이스를 분리한다.
- YOLO-Seg는 탐지와 인스턴스 마스크 동시 생성 경로, SAM 2.1은 프롬프트 기반 정밀 분리 후보.
- 로컬 VLM 및 API 의미론 추론은 장시간 작업 경로로 분리한다. 로컬/API 혼용 가능.
- ONNX Runtime은 범용 추론 어댑터 후보이며 Ultralytics SDK를 필수로 대체하지 않는다.
- 원본 가중치는 공식 배포처에서 별도 확보; 모델/코드 라이선스 및 재배포 조건을 개별 확인. GitHub public만으로 라이선스 준수가 보장되지 않는다. THIRD_PARTY_NOTICES 관리는 의존성 확정 후 수행.

## 4. 비교 시험 계획
1080p 입력에서 모델 크기별 탐지/추적 FPS, p50/p95 지연, CPU/GPU/RAM, 마스크 품질, API 지연/오류, 출력 안정성 비교. 하드웨어, 데이터셋, 런타임 및 모델 버전 고정 후 기록. 현재 실측 및 최종 버전 고정 없음.

## 5. 공식 근거
- [MediaMTX](https://mediamtx.org/docs/kickoff/introduction), [GStreamer](https://gstreamer.freedesktop.org/documentation/application-development/)
- [Ultralytics 모델](https://docs.ultralytics.com/models/), [라이선스](https://www.ultralytics.com/license), [AGPL-3.0](https://www.gnu.org/licenses/agpl-3.0.html)
- [YOLOX](https://github.com/Megvii-BaseDetection/YOLOX), [ByteTrack](https://github.com/FoundationVision/ByteTrack), [SAM 2](https://github.com/facebookresearch/sam2)
- [ONNX Runtime](https://onnxruntime.ai/), [Qwen3-VL-2B](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct)
- [OpenAI API](https://platform.openai.com/docs/), [Gemini API](https://ai.google.dev/gemini-api/docs)
- [SQLite](https://www.sqlite.org/whentouse.html), [Python asyncio](https://docs.python.org/3/library/asyncio.html)
