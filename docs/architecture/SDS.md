# MISA-SDS — Software Design Specification

Version: 0.0.1 | Status: Draft
기반: [FDS](../requirements/FDS.md), [SRS](../requirements/SRS.md), [TER](TER.md). 기존 설계 논의를 통합한 신규 초안.

## 1. 아키텍처
Pipeline + Hexagonal Architecture, 일부 event-driven 처리. 초기 modular monolith이며 외부 MediaMTX와 연동한다. 단일 입력 스트림에서 독립적인 처리 모듈 및 기능별 추론 어댑터를 조립한다.

```mermaid
flowchart LR
    Source --> MTX[MediaMTX]
    MTX --> IN[GStreamer input]
    IN --> FM[Bounded frame buffer]
    FM --> PE[PipelineEngine]
    PE --> DET[DetectionModule]
    DET --> TRK[TrackingModule]
    TRK --> SEG[SegmentationModule optional]
    TRK --> Q[Bounded analysis queue]
    Q --> WORK[Async inference workers]
    DET --> RM[ResultManager]
    TRK --> RM
    SEG --> RM
    WORK --> RM
    RM --> OR[OutputRouter]
    OR --> VO[GStreamer video output]
    VO --> MTX
    OR --> IO[Image output]
    OR --> MO[Metadata and event output]
    OR --> ST[Optional storage]
```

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

## 5. 데이터와 저장
논리 ERD는 메모리 객체/설정/선택적 DB를 함께 표현한다. 실시간 Frame/Detection/Track은 기본적으로 메모리 관리; 설정은 YAML/Pydantic; 선택적 기록은 SQLite; 대용량 영상/이미지/마스크는 파일 또는 미디어 서버 참조. SQLite 스키마, 보존 주기와 파일 삭제 정책은 추후 확정.

## 6. 패키지 배치 (제안)
```text
src/misa/
  domain/
  application/
  processing/
  providers/
    local/
    remote/
  input/
  output/
  storage/
  monitoring/
configs/
tests/
docs/
```

## 7. 구현 단계 및 미확정 사항
P0: RTSP 입력, 탐지/추적, 영상/JSON 출력, CLI 및 측정. P1: 분리·의미론·API·재연결·DAG. P2: 영속 저장. 큐 크기, 스레드/프로세스 구성, 모델 공유, 정확한 DTO/메서드, 보안 배포와 실제 성능은 미확정.

## 8. 참조
[Hexagonal Architecture](https://alistair.cockburn.us/hexagonal-architecture/), [Pipes and Filters](https://learn.microsoft.com/en-us/azure/architecture/patterns/pipes-and-filters), [ERD](../design/ERD.md), [Class Diagram](../design/class-diagram.md), [Sequence Diagram](../design/sequence-diagram.md).
