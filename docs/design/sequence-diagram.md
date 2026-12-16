# MISA-SD — UML Sequence Diagram

Version: 0.0.1 | 앞부분은 목표 설계다. 현재 실행 경로는 문서 하단과 [구현 현황](../IMPLEMENTATION.md)을 참고한다.
Misa = 추론 제공자, ShinigamiEye = 모델 정의. 요구사항 참조는 재구성된 [SRS](../requirements/SRS.md)의 잠정 ID를 사용한다.

## SD-001 전체 실행 (P0)

![SD-001 전체 실행 (P0)](../diagrams/images/design/sequence-diagram/01.png)

[Mermaid source](../diagrams/sources/design/sequence-diagram/01.mmd)

## SD-002 초기화 (P0)
FR-CTL, FR-PLN, FR-INF, FR-LOC, FR-INP.

![SD-002 초기화 (P0)](../diagrams/images/design/sequence-diagram/02.png)

[Mermaid source](../diagrams/sources/design/sequence-diagram/02.mmd)

## SD-003 로컬 추론 (P0)
FR-LOC, FR-INF, FR-PRC-DET, FR-PRC-TRK.

![SD-003 로컬 추론 (P0)](../diagrams/images/design/sequence-diagram/03.png)

[Mermaid source](../diagrams/sources/design/sequence-diagram/03.mmd)

## SD-004 API 추론 (P1)
FR-API, FR-INF, FR-RES.

![SD-004 API 추론 (P1)](../diagrams/images/design/sequence-diagram/04.png)

[Mermaid source](../diagrams/sources/design/sequence-diagram/04.mmd)

## SD-005 탐지/추적/분리 (P0-P1)
FR-PRC-DET, FR-PRC-TRK, FR-PRC-SEG.

![SD-005 탐지/추적/분리 (P0-P1)](../diagrams/images/design/sequence-diagram/05.png)

[Mermaid source](../diagrams/sources/design/sequence-diagram/05.mmd)

SAM 2.1은 예시이며 YOLO-Seg 경로는 단일 추론에서 탐지와 마스크를 함께 얻을 수 있다.

## SD-006 혼합 추론 (P1)

![SD-006 혼합 추론 (P1)](../diagrams/images/design/sequence-diagram/06.png)

[Mermaid source](../diagrams/sources/design/sequence-diagram/06.mmd)

장시간 로컬 VLM도 비동기 경로를 사용할 수 있다. 실제 지연 시간은 미측정.

## SD-007 출력 (P0-P1; 저장 P2)
FR-VID, FR-IMG, FR-DAT, FR-EVT, FR-STG.

![SD-007 출력 (P0-P1; 저장 P2)](../diagrams/images/design/sequence-diagram/07.png)

[Mermaid source](../diagrams/sources/design/sequence-diagram/07.mmd)

## SD-008 입력 연결 복구 (P1 · 미구현)
FR-INP-REC, FR-RES.

![SD-008 입력 연결 복구 (P1)](../diagrams/images/design/sequence-diagram/08.png)

[Mermaid source](../diagrams/sources/design/sequence-diagram/08.mmd)

## SD-009 종료 (P0)
FR-CTL.

![SD-009 종료 (P0)](../diagrams/images/design/sequence-diagram/09.png)

[Mermaid source](../diagrams/sources/design/sequence-diagram/09.mmd)

## 공통 정책 및 근거
실시간 경로와 장시간 추론 경로 분리, 선택적 출력/저장, 세션 및 프레임 연계, 제한된 큐와 재시도. 스레드 구성, 큐 크기, 메서드 시그니처와 종료 deadline은 미확정. 설계 모델이며 실제 실행 시험이 아니다.

[OMG UML](https://www.omg.org/spec/UML/2.5.1/), [Mermaid](https://mermaid.js.org/syntax/sequenceDiagram.html), [GStreamer](https://gstreamer.freedesktop.org/documentation/application-development/), [MediaMTX](https://mediamtx.org/docs/kickoff/introduction), [Python asyncio](https://docs.python.org/3/library/asyncio.html), [Class Diagram](class-diagram.md).

## SD-010 · 관리 연결 적용과 주 출력 확인

![SD-010 · 관리 연결 적용과 주 출력 확인](../diagrams/images/design/sequence-diagram/10.png)

[Mermaid 원본](../diagrams/sources/design/sequence-diagram/10.mmd)

기본 확인 창은 25초다. [관리 설정](../../src/misa/managed.py)과 [출력 작업자](../../src/misa/output.py)의 확인 범위는 로컬 어댑터 수락까지다. 최종 재생은 [UI-03](UID.md)에서 확인한다.

## SD-011 · 공유 Eyes와 요청 실패 격리

![SD-011 · 공유 Eyes와 요청 실패 격리](../diagrams/images/design/sequence-diagram/11.png)

[Mermaid 원본](../diagrams/sources/design/sequence-diagram/11.mmd)

요청 ID 불일치나 통신 실패도 같은 폐기 경로를 따른다. 오류 프레임을 탐지 0건으로 바꾸지 않는다. [클라이언트](../../src/misa/shared_inference.py) · [서버](../../src/misa/eyes.py)
