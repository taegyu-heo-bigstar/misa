# MISA-CD — UML Class Diagram

Version: 0.0.1 | 앞부분은 목표 설계다. 현재 실행 경로는 문서 하단과 [구현 현황](../IMPLEMENTATION.md)을 참고한다.

## 1. 전체 구조

![1. 전체 구조](../diagrams/images/design/class-diagram/01.png)

[Mermaid source](../diagrams/sources/design/class-diagram/01.mmd)

## 2. Core / Pipeline

![2. Core / Pipeline](../diagrams/images/design/class-diagram/02.png)

[Mermaid source](../diagrams/sources/design/class-diagram/02.mmd)

## 3. Processing modules

![3. Processing modules](../diagrams/images/design/class-diagram/03.png)

[Mermaid source](../diagrams/sources/design/class-diagram/03.mmd)

Tracker는 상태형 별도 계약이다. 분류 및 자세 추정은 확장 후보.

## 4. Inference (Misa / ShinigamiEye)

![4. Inference (Misa / ShinigamiEye)](../diagrams/images/design/class-diagram/04.png)

[Mermaid source](../diagrams/sources/design/class-diagram/04.mmd)

기능별 포트와 로컬/원격 구분은 독립적인 축이다. Python Protocol/ABC 또는 조합 방식 중 상세 구현은 미확정이며 위 관계가 다중 상속을 강제하지 않는다. ShinigamiEye는 모델 정의/참조이며 실제 추론 연산은 Misa가 런타임에 위임한다.

## 5. Domain

![5. Domain](../diagrams/images/design/class-diagram/05.png)

[Mermaid source](../diagrams/sources/design/class-diagram/05.mmd)

ERD와 일관되게 frame_id/track_uid를 UUID로 통일하고 순번/local_track_id는 별도 정수로 유지했다. 세부 DTO 및 nullable 여부는 ERD를 따른다.

## 6. Input / Output

![6. Input / Output](../diagrams/images/design/class-diagram/06.png)

[Mermaid source](../diagrams/sources/design/class-diagram/06.mmd)

MediaMTX는 외부 시스템이다. 실제 영상 출력에는 원본/처리된 프레임 참조가 함께 전달되어야 하며 시그니처는 상세 구현에서 확정한다.

## 7. Async inference

![7. Async inference](../diagrams/images/design/class-diagram/07.png)

[Mermaid source](../diagrams/sources/design/class-diagram/07.mmd)

## 8. 원칙 및 근거
Domain/Application은 외부 구현체에 직접 의존하지 않고, Adapter가 내부 포트를 구현한다. MisaApplication은 composition root. 관계 표기: 상속 <|--, 구현 <|.., 합성 *--, 집합 o--, 연관 -->, 의존 ..>. 설계는 실제 코드 역설계가 아니며 구체적인 시그니처와 생명주기는 구현 시 검증한다.

[OMG UML 2.5.1](https://www.omg.org/spec/UML/2.5.1/), [Mermaid](https://mermaid.js.org/syntax/classDiagram.html), [SDS](../architecture/SDS.md), [ERD](ERD.md).

## 9. 실행 객체와 공유 추론 경계 · 구현

![9. 실행 객체와 공유 추론 경계 · 구현](../diagrams/images/design/class-diagram/08.png)

[Mermaid 원본](../diagrams/sources/design/class-diagram/08.mmd)

[CLI](../../src/misa/cli.py)가 의존성을 조립한다. 점선은 별도 Eyes 프로세스로 가는 HTTP 요청이다. [PipelineEngine](../../src/misa/processing.py)은 추적 상태를 로컬에서 유지하고 [OutputRouter](../../src/misa/output.py)는 어댑터마다 작업자를 하나씩 생성한다.
