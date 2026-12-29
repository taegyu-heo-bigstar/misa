# Misa 문서 · 0.0.1

자체 GUI는 영상 파일 또는 스트림 하나를 처리한다. CLI 실행은 스트림 하나를 처리한다. 같은 PC에서 Ringo와 함께 쓸 때는 사설 RTSP를 읽는다. CLI에서 공유 Eyes 주소를 직접 지정할 수 있다.

| 읽는 목적 | 문서 |
|---|---|
| 설치와 실행 모드 결정 | [빠른 시작](../README.md) · [단일 PC 구성](SINGLE-HOST.ko.md) · [Ringo 직접 연결](DISCOVERY.ko.md) · [이전 Watari 배포 전환](WATARI-INTEGRATION.md) |
| 구현 범위와 인수 시험 | [기능 정의서](requirements/FDS.md) · [SRS](requirements/SRS.md) · [구현 현황](IMPLEMENTATION.md) |
| 자체 GUI와 CLI 사용법 | [화면 정의서 · 스트림과 영상 파일 입력, 분석, 결과 저장, CLI](design/UID.md) · [버전 계약](VERSIONING.md) |
| 설계와 구현 비교 | [SDS](architecture/SDS.md) · [기술 선정](architecture/TER.md) · [ERD](design/ERD.md) |
| 호출 흐름과 클래스 확인 | [시퀀스](design/sequence-diagram.md) · [클래스](design/class-diagram.md) · [Mermaid 원본 목록](diagrams/README.md) |

FR 항목과 논리 모델에는 목표 설계가 포함된다. 현재 구현과 대응하는 경로는 각 명세의 MH 항목, 물리 저장 모델, SD-011을 먼저 본다. 정상 처리 여부는 입력 수신, 추론 성공, 출력 수락, 최종 소비자 수신을 구분해 확인한다.
