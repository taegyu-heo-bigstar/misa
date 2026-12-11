# MISA-ERD — Entity Relationship Diagram

Version: 0.0.1 | Status: Logical design
18개 논리 엔티티. MISA는 추론 제공자, SHINIGAMI_EYE는 모델이다. 실제 DB 테이블 생성은 별도 결정한다.

## 1. 전체 관계
```mermaid
erDiagram
    STREAM ||--o{ SESSION : receives
    PIPELINE ||--o{ SESSION : executes
    PIPELINE ||--|{ PIPELINE_STAGE : contains
    PROCESSING_MODULE ||--o{ PIPELINE_STAGE : implements
    PIPELINE_STAGE ||--o{ STAGE_DEPENDENCY : dependent
    PIPELINE_STAGE ||--o{ STAGE_DEPENDENCY : prerequisite
    MISA ||--o{ SHINIGAMI_EYE : provides
    SHINIGAMI_EYE o|--o{ PIPELINE_STAGE : assigned
    SESSION ||--o{ FRAME : contains
    SESSION ||--o{ TRACK : maintains
    FRAME ||--o{ DETECTION : contains
    FRAME ||--o{ TRACK_OBSERVATION : captures
    TRACK ||--o{ TRACK_OBSERVATION : maintains
    DETECTION o|--o| TRACK_OBSERVATION : associated
    FRAME ||--o{ SEGMENTATION : contains
    DETECTION o|--o{ SEGMENTATION : references
    TRACK o|--o{ SEGMENTATION : references
    FRAME ||--o{ INFERENCE_REQUEST : triggers
    SHINIGAMI_EYE ||--o{ INFERENCE_REQUEST : executes
    PIPELINE_STAGE ||--o{ INFERENCE_REQUEST : requests
    TRACK o|--o{ INFERENCE_REQUEST : targets
    INFERENCE_REQUEST ||--o| ANALYSIS_RESULT : produces
    SESSION ||--o{ OUTPUT_ARTIFACT : generates
    FRAME o|--o{ OUTPUT_ARTIFACT : references
    TRACK o|--o{ OUTPUT_ARTIFACT : references
    SESSION ||--o{ EVENT : generates
    TRACK o|--o{ EVENT : concerns
    SESSION ||--o{ PERFORMANCE_METRIC : records
```

## 2. 입력/세션
```mermaid
erDiagram
    STREAM ||--o{ SESSION : receives
    SESSION ||--o{ FRAME : contains
    SESSION ||--o{ TRACK : maintains
    STREAM {
        uuid stream_id PK
        string name
        string protocol
        string source_uri
        string codec
        datetime created_at
    }
    SESSION {
        uuid session_id PK
        uuid stream_id FK
        uuid pipeline_id FK
        string status
        datetime started_at
        datetime ended_at
        string termination_reason
    }
    FRAME {
        uuid frame_id PK
        uuid session_id FK
        bigint sequence_number
        bigint pts_ns
        datetime received_at
        int width
        int height
        string pixel_format
    }
    TRACK {
        uuid track_uid PK
        uuid session_id FK
        int local_track_id
        string state
        datetime first_seen_at
        datetime last_seen_at
    }
```
## 3. 파이프라인
```mermaid
erDiagram
    PIPELINE ||--|{ PIPELINE_STAGE : contains
    PROCESSING_MODULE ||--o{ PIPELINE_STAGE : implements
    PIPELINE_STAGE ||--o{ STAGE_DEPENDENCY : dependent
    PIPELINE_STAGE ||--o{ STAGE_DEPENDENCY : prerequisite
    SHINIGAMI_EYE o|--o{ PIPELINE_STAGE : assigned
    PIPELINE {
        uuid pipeline_id PK
        string name
        string version
        string description
        datetime created_at
    }
    PROCESSING_MODULE {
        uuid module_id PK
        string name
        string module_type
        string implementation
        string version
        boolean stateful
    }
    PIPELINE_STAGE {
        uuid stage_id PK
        uuid pipeline_id FK
        uuid module_id FK
        uuid eye_id FK
        boolean enabled
        int interval_ms
        string execution_mode
        string failure_policy
        json configuration
    }
    STAGE_DEPENDENCY {
        uuid stage_id PK,FK
        uuid prerequisite_stage_id PK,FK
    }
    SHINIGAMI_EYE {
        uuid eye_id PK
        string name
    }
```
## 4. 추론
```mermaid
erDiagram
    MISA ||--o{ SHINIGAMI_EYE : provides
    SHINIGAMI_EYE ||--o{ INFERENCE_REQUEST : executes
    INFERENCE_REQUEST ||--o| ANALYSIS_RESULT : produces
    MISA {
        uuid misa_id PK
        string name
        string provider_type
        string runtime
        string endpoint
        string credential_ref
        boolean enabled
        json configuration
    }
    SHINIGAMI_EYE {
        uuid eye_id PK
        uuid misa_id FK
        string name
        string version
        string task_type
        string model_uri
        string license
        json configuration
    }
    INFERENCE_REQUEST {
        uuid request_id PK
        uuid frame_id FK
        uuid stage_id FK
        uuid eye_id FK
        uuid track_uid FK
        string status
        datetime created_at
        datetime started_at
        datetime completed_at
        datetime deadline
        int retry_count
        string error_code
    }
    ANALYSIS_RESULT {
        uuid result_id PK
        uuid request_id FK
        string analysis_type
        string schema_version
        json result_data
        datetime created_at
        datetime expires_at
    }
```
예: MISA = Ultralytics, ONNX Runtime, Meta SAM, Qwen, OpenAI, Gemini; SHINIGAMI_EYE = YOLO26n/s, YOLO26n-seg, SAM 2.1, Qwen3-VL-2B, API model ID. 모델은 제공자별 실행 구성으로 표현하며 비밀값은 credential_ref로만 참조한다.

## 5. 객체 처리
```mermaid
erDiagram
    FRAME ||--o{ DETECTION : contains
    FRAME ||--o{ TRACK_OBSERVATION : captures
    TRACK ||--o{ TRACK_OBSERVATION : maintains
    DETECTION o|--o| TRACK_OBSERVATION : associated
    FRAME ||--o{ SEGMENTATION : contains
    DETECTION o|--o{ SEGMENTATION : references
    TRACK o|--o{ SEGMENTATION : references
    DETECTION {
        uuid detection_id PK
        uuid frame_id FK
        uuid stage_id FK
        uuid eye_id FK
        int class_id
        string class_name
        float confidence
        float x_min
        float y_min
        float x_max
        float y_max
    }
    TRACK {
        uuid track_uid PK
        uuid session_id FK
        int local_track_id
        string state
        datetime first_seen_at
        datetime last_seen_at
    }
    TRACK_OBSERVATION {
        uuid observation_id PK
        uuid track_uid FK
        uuid frame_id FK
        uuid detection_id FK
        float x_min
        float y_min
        float x_max
        float y_max
        string position_source
    }
    SEGMENTATION {
        uuid segmentation_id PK
        uuid frame_id FK
        uuid stage_id FK
        uuid eye_id FK
        uuid detection_id FK
        uuid track_uid FK
        string mask_uri
        string mask_format
        string coordinate_space
        float confidence
    }
    FRAME {
        uuid frame_id PK
        uuid session_id FK
        bigint sequence_number
    }
```
추적 위치는 탐지 없이 예측될 수 있어 detection_id는 nullable이다.

## 6. 출력/지표
```mermaid
erDiagram
    SESSION ||--o{ OUTPUT_ARTIFACT : generates
    SESSION ||--o{ EVENT : generates
    SESSION ||--o{ PERFORMANCE_METRIC : records
    FRAME o|--o{ OUTPUT_ARTIFACT : references
    TRACK o|--o{ OUTPUT_ARTIFACT : references
    TRACK o|--o{ EVENT : concerns
    OUTPUT_ARTIFACT {
        uuid artifact_id PK
        uuid session_id FK
        uuid frame_id FK
        uuid track_uid FK
        string artifact_type
        string format
        string protocol
        string uri
        bigint size_bytes
        datetime created_at
        datetime expires_at
    }
    EVENT {
        uuid event_id PK
        uuid session_id FK
        uuid track_uid FK
        string event_type
        string severity
        json payload
        datetime occurred_at
    }
    PERFORMANCE_METRIC {
        uuid metric_id PK
        uuid session_id FK
        uuid stage_id FK
        string metric_name
        double metric_value
        string unit
        datetime measured_at
    }
```

## 7. 무결성 및 저장
- UNIQUE FRAME(session_id, sequence_number), TRACK(session_id, local_track_id), TRACK_OBSERVATION(track_uid, frame_id), ANALYSIS_RESULT(request_id).
- DETECTION 연결 0..1, 해당 연결의 유일성은 초기 단일 tracker 가정. 다중 tracker 도입 시 재검토.
- Optional FK: stage의 eye_id, 관측 detection_id, segmentation의 detection_id/track_uid, 요청 track_uid, artifact의 frame_id/track_uid, event의 track_uid.
- 동일 세션 참조, 동일 pipeline 내 의존성, DAG 순환 금지, 박스 유효성, confidence 범위 0~1, 실행 인스턴스당 활성 세션 최대 1.
- STREAM/PIPELINE/STAGE/DEPENDENCY/PROCESSING_MODULE/MISA/SHINIGAMI_EYE는 YAML 또는 코드로 관리 가능. FRAME/DETECTION/TRACK/OBSERVATION/SEGMENTATION은 기본 메모리. SESSION 기록 권장; 나머지는 선택적으로 SQLite. 대용량 데이터는 파일/미디어 참조.
- UUID 및 실제 DB 스키마는 미확정.

근거: [SRS](../requirements/SRS.md), [SDS](../architecture/SDS.md), [ByteTrack](https://github.com/FoundationVision/ByteTrack), [SQLite](https://www.sqlite.org/whentouse.html).
