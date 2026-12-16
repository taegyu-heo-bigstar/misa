# MISA-SDS — Software Design Specification

Version: 0.0.1 | Status: Draft
기반: [FDS](../requirements/FDS.md), [SRS](../requirements/SRS.md), [TER](TER.md). 1~4절은 목표 구조이며 5~7절은 현재 실행 경로다.

## 1. 아키텍처
Pipeline + Hexagonal Architecture, 일부 event-driven 처리. 초기 modular monolith이며 외부 MediaMTX와 연동한다. 단일 입력 스트림에서 독립적인 처리 모듈 및 기능별 추론 어댑터를 조립한다.

![1. 아키텍처](../diagrams/images/architecture/SDS/01.png)

[Mermaid source](../diagrams/sources/architecture/SDS/01.mmd)

## 2. 명명 규칙
- Misa: 기존 InferenceProvider; 추론 실행 및 자원 관리.
- ShinigamiEye: 기존 Model; 모델/가중치/API 모델 참조 및 설정.
- LocalMisa / RemoteMisa: 로컬/원격 구현체 분류.
- DB: misa, shinigami_eye. 일반 컴퓨터 비전 개념은 Frame, Detection, Track 등 유지.
- MisaApplication은 최상위 조립 및 생명주기 관리. EyeDeal, DeathNote, RuleBook 등은 추가 채택 여부 미정.

## 3. 구성 요소
| 구성 요소 | 책임 |
|---|---|
| MisaApplication | 초기화, 세션 생성, 시작/종료, 상태 조회 |
| PipelineEngine | 모듈 조립, 실행 순서/의존성 검증, 프레임 처리 |
| FrameManager | 제한 버퍼, overflow 정책, 프레임 소유권 |
| ProcessingModule | initialize/process/reset/shutdown 계약 |
| Misa | 기능별 추론 포트, 모델 준비, 추론, 정규화 |
| Tracker | 상태형 객체 추적, 순서 보존, 세션 리셋 |
| AsyncInferenceManager | 제한 큐, deadline, worker, cancellation, retry |
| ResultManager | 결과 통합 및 세션/대상/시간 유효성 검증 |
| OutputRouter | 독립적인 출력 경로 및 소비자 격리 |
| StorageAdapter | 선택적 SQLite/파일 영속화 |
| MetricsCollector | 처리율/지연/오류/큐 상태 |

## 4. 실행 정책
- 실시간 경로는 프레임 순번을 보존하며 탐지·추적을 우선한다. 버퍼 포화 시 설정 가능한 드롭 정책을 사용하고 추적에 시간 간격을 전달한다.
- 로컬 또는 API 장시간 추론은 제한 큐에 요청을 제출한다. 큐가 가득 찬 경우 거부/폐기 정책을 적용한다.
- 결과는 session_id, frame_id, request_id, 필요 시 track_uid 및 stage/model 정보로 연계한다. 이전 세션 또는 만료 결과는 현재 상태에 적용하지 않는다.
- 외부 API 전송은 정책 확인 후 수행한다. 원격 장애가 실시간 경로를 중단시키지 않도록 한다.
- 입력 재연결에서 추적 연속성 미보장 시 세션 및 상태 초기화. 종료 시 작업 접수 중단, 제한된 drain/cancel, 출력/저장 flush, 자원 해제.
- 출력 영상, 이미지, 메타데이터, 이벤트는 활성화 및 버퍼 설정을 독립 적용한다.

## 5. 실행 모드와 조립 · 구현 기준

| 모드 | 입력 | 탐지 및 추적 | 의존 관계 |
|---|---|---|---|
| 단독 | 설정의 RTSP | 기본 로컬 YOLO, 선택적 ByteTrack | Watari와 Ringo 없이 실행 |
| Ringo와 함께 | 같은 PC의 사설 RTSP | 단독과 동일 | Ringo가 영상 제공. 모바일 세션과 별도 수명 |
| 관리 | 연결 JSON의 Ringo 또는 외부 URL | 내부 Eyes 탐지, 인스턴스별 추적 | Watari가 연결 설정. 분리 모델 비활성 |

[cli.py](../../src/misa/cli.py)는 입력, 처리기, 출력 작업자를 조립한다. [application.py](../../src/misa/application.py)는 세션별 캡처 스레드와 기본 용량 2의 대기열을 갖는다. 오래된 대기 프레임을 먼저 버린다. [processing.py](../../src/misa/processing.py)는 순번 검사 → 탐지 → 선택적 추적 → 선택적 분리 → 비동기 의미 분석 순서로 실행한다. 일반 DAG와 자동 재연결은 목표 설계다. 추적기는 처리 프레임 수로 경과를 계산한다.

## 6. 관리 설정과 추론 계약

- [managed.py](../../src/misa/managed.py)는 최대 65,536바이트의 JSON에서 정확히 `ringo_id`, `video_url`, `eyes_id`를 읽는다. 앞 두 필드 중 하나만 선택하며 미사용 값은 null로 둔다. 별칭은 `[A-Za-z0-9][A-Za-z0-9-]{0,62}`에 맞춘다. Ringo는 환경변수에서 읽기 전용 계정을 받아 내부 경로 `/live/camera-1`에 연결한다.
- 연결 JSON의 키를 정렬하고 공백 없이 UTF-8로 직렬화한 뒤 SHA-256 지문을 만든다. 지문은 요청한 연결 설정의 일치 여부를 나타낸다. 모델 파일과 자격 증명은 지문 범위 밖이다.
- [Eyes](../../src/misa/eyes.py)의 단일 작업자가 기본 FIFO 16개를 처리한다. 클라이언트별 동시 요청은 한 개다. 내부 HTTP 요청에 토큰과 요청 ID를 붙이며 BGR 3채널 uint8, 가로·세로 각각 최대 4,096, 본문 최대 8 MiB를 검사한다. 큐 대기 0.5초, 서버 결과 대기 2.5초, 클라이언트 HTTP 타임아웃 설정은 3초다.
- 내부 Eyes 경로와 외부 의미 분석은 독립 설정이다. 후자는 명시적으로 허용할 때만 전체 프레임 JPEG를 전송한다. 기밀성 유지 구성에서는 외부 전송을 끄고 사설 브리지 밖에 RTSP와 Eyes를 노출하지 않는다.

## 7. 출력과 수명주기

[output.py](../../src/misa/output.py)는 RTSP, JSONL, 이미지, SQLite 순으로 활성 출력만 조립한 목록을 받는다. 작업자별 큐와 실패 상태를 분리한다. 첫 번째 작업자만 publish 성공 후 상태를 교체한다. 상태 기록 실패는 상태를 무효화하고 출력은 계속한다. 종료 시 주 작업자는 상태 파일을 지운다.

JSONL과 SQLite는 같은 메타데이터를 직렬화한다. 인스턴스마다 미디어 경로, 파일과 볼륨을 분리한다. 운영자는 이미지 보관 기간과 저장 용량을 외부에서 관리해야 한다. [화면 정의](../design/UID.md)에서 처리 통계와 수신 성공의 범위를 확인한다.

## 8. 참조
[Hexagonal Architecture](https://alistair.cockburn.us/hexagonal-architecture/), [Pipes and Filters](https://learn.microsoft.com/en-us/azure/architecture/patterns/pipes-and-filters), [ERD](../design/ERD.md), [Class Diagram](../design/class-diagram.md), [Sequence Diagram](../design/sequence-diagram.md).
