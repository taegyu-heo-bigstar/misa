# misa Documentation

Version: **0.0.1** | Status: Draft / pre-implementation | 2026-12-11

misa는 단일 영상 스트림을 입력받아 교체 가능한 로컬/API 추론 모듈로 처리하는 범용 영상 처리 엔진이다. ringo 및 졸업작품과 독립적인 프로젝트다.

| 문서 | 식별자 | 내용 |
|---|---|---|
| [기능 정의서](requirements/FDS.md) | MISA-FDS | 기능 범위 및 우선순위 |
| [요구사항 명세서](requirements/SRS.md) | MISA-SRS | 시스템 요구사항 및 인수 기준 |
| [기술 선정 보고서](architecture/TER.md) | MISA-TER | 기술 선정과 근거 |
| [아키텍처 설계](architecture/SDS.md) | MISA-SDS | 구성 요소 및 실행 정책 |
| [ERD](design/ERD.md) | MISA-ERD | 논리 데이터 모델 |
| [클래스 다이어그램](design/class-diagram.md) | MISA-CD | UML 클래스 설계 |
| [시퀀스 다이어그램](design/sequence-diagram.md) | MISA-SD | UML 실행 흐름 |

## 정리 이력
- 기존 초안의 버전 표기를 0.0.1로 통일.
- MediaMTX 사용, Ultralytics YOLO 우선, AGPL-3.0 적용.
- InferenceProvider → Misa, Model → ShinigamiEye. DB 명칭 misa, shinigami_eye.
- FDS/SRS/TER 초기 원문 전문을 재확보하지 못하여 확인 가능한 대화와 후속 설계에서 재구성함. 요구사항 번호의 원문 일치 여부는 미검증이며 새 번호는 이 문서 세트의 잠정 기준이다.
- SDS는 기존 논의를 정리한 신규 설계 초안이다. 구현·성능 시험·라이선스 전체 의존성 검증은 아직 수행하지 않았다.
- 기존 README와 LICENSE는 변경하지 않는다.
