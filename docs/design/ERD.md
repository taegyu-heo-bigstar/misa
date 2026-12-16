# MISA-ERD — Entity Relationship Diagram

Version: 0.0.1 | Status: Logical design
18개 논리 엔티티. MISA는 추론 제공자, SHINIGAMI_EYE는 모델이다. 현재 SQLite 테이블은 8절에 별도로 기술한다.

## 1. 전체 관계
![1. 전체 관계](../diagrams/images/design/ERD/01.png)

[Mermaid source](../diagrams/sources/design/ERD/01.mmd)

## 2. 입력/세션
![2. 입력/세션](../diagrams/images/design/ERD/02.png)

[Mermaid source](../diagrams/sources/design/ERD/02.mmd)
## 3. 파이프라인
![3. 파이프라인](../diagrams/images/design/ERD/03.png)

[Mermaid source](../diagrams/sources/design/ERD/03.mmd)
## 4. 추론
![4. 추론](../diagrams/images/design/ERD/04.png)

[Mermaid source](../diagrams/sources/design/ERD/04.mmd)
예: MISA = Ultralytics, ONNX Runtime, Meta SAM, Qwen, OpenAI, Gemini; SHINIGAMI_EYE = YOLO26n/s, YOLO26n-seg, SAM 2.1, Qwen3-VL-2B, API model ID. 모델은 제공자별 실행 구성으로 표현하며 비밀값은 credential_ref로만 참조한다.

## 5. 객체 처리
![5. 객체 처리](../diagrams/images/design/ERD/05.png)

[Mermaid source](../diagrams/sources/design/ERD/05.mmd)
추적 위치는 탐지 없이 예측될 수 있어 detection_id는 nullable이다.

## 6. 출력/지표
![6. 출력/지표](../diagrams/images/design/ERD/06.png)

[Mermaid source](../diagrams/sources/design/ERD/06.mmd)

## 7. 무결성 및 저장
- UNIQUE FRAME(session_id, sequence_number), TRACK(session_id, local_track_id), TRACK_OBSERVATION(track_uid, frame_id), ANALYSIS_RESULT(request_id).
- DETECTION 연결 0..1, 해당 연결의 유일성은 초기 단일 tracker 가정. 다중 tracker 도입 시 재검토.
- Optional FK: stage의 eye_id, 관측 detection_id, segmentation의 detection_id/track_uid, 요청 track_uid, artifact의 frame_id/track_uid, event의 track_uid.
- 동일 세션 참조, 동일 pipeline 내 의존성, DAG 순환 금지, 박스 유효성, confidence 범위 0~1, 실행 인스턴스당 활성 세션 최대 1.
- STREAM/PIPELINE/STAGE/DEPENDENCY/PROCESSING_MODULE/MISA/SHINIGAMI_EYE는 YAML 또는 코드로 관리 가능. FRAME/DETECTION/TRACK/OBSERVATION/SEGMENTATION은 기본 메모리. SESSION 기록 권장; 나머지는 선택적으로 SQLite. 대용량 데이터는 파일/미디어 참조.
- 논리 모델 전체의 영속화는 미정이다.

근거: [SRS](../requirements/SRS.md), [SDS](../architecture/SDS.md), [ByteTrack](https://github.com/FoundationVision/ByteTrack), [SQLite](https://www.sqlite.org/whentouse.html).

## 8. 선택적 SQLite 저장과 JSON 구조 · 구현

![8. 선택적 SQLite 저장과 JSON 구조 · 구현](../diagrams/images/design/ERD/07.png)

[Mermaid 원본](../diagrams/sources/design/ERD/07.mmd)

실제 테이블은 `frame_result` 하나다. 나머지는 [metadata()](../../src/misa/domain.py)의 JSON 내부 구조다. `(session_id, sequence_number)`가 복합 UNIQUE이며 프레임 ID와 함께 중복을 제한한다. [SQLiteOutputAdapter](../../src/misa/output.py)는 최초 저장 때 WAL과 스키마를 준비하고 INSERT OR REPLACE를 수행한다. 원본 BGR 바이트는 payload에 포함되지 않는다. 이미지 파일과 SQLite에 대한 자동 보존 기한은 구현되지 않았다.
