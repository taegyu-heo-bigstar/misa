# 단일 PC에서의 영상 분석과 공유 추론

**Misa는 입력 영상에서 객체를 분리하고 추적하며 분석한다.** 한 프로세스는 한 입력 스트림을 맡는다. Ringo 및 선택적으로 사용하는 Eyes는 Misa와 같은 PC에 둔다. 제품 버전은 [VERSION](../VERSION)을 따른다.

## 현재 실행 조합

| 구성 | 입력과 추론 | 의존성 |
|---|---|---|
| Misa 단독 | 외부 H.264 RTSP 입력과 로컬 모델 | 입력 스트림, GStreamer, 모델 가중치 |
| Ringo + Misa | PC 내부 전용 네트워크의 읽기 전용 RTSP 계정과 로컬 모델 | Ringo의 사설 RTSP 설정과 일반 Misa 입력 설정 |
| Misa CLI + 공유 Eyes | RTSP 입력과 사설 Eyes 서버 | Misa별 YAML 설정, Eyes 토큰, 별도 출력 경로 |

일반 실행은 [기본 설정](../configs/default.yaml)에서 시작한다. Ringo와 연결할 때는 [Ringo 직접 연결 안내](DISCOVERY.ko.md)에 따라 내부 브리지와 읽기 전용 계정을 준비한다. Misa의 입력에 Ringo 전용 RTSP 주소와 `live/camera-1` 경로를 지정한다. 자격 증명이 포함된 설정은 저장소나 로그에 남기지 않는다.

Misa를 여러 개 실행할 때는 인스턴스마다 출력 볼륨과 RTSP 게시 경로를 분리한다.

## 어떤 결과를 신뢰할 수 있는가

- **검출과 추적** — 기본 경로는 YOLO 검출과 ByteTrack 추적이다. 같은 모델을 공유해도 스트림별 추적 상태는 각 Misa에 둔다. 로컬 추적 번호를 카메라나 세션을 넘는 영구 식별자로 사용하지 않는다.
- **분할** — 로컬 실행에서 YOLO-Seg를 활성화하면 단일 패스로 검출·분할을 함께 수행하고 `detection_id` 및 `local_track_id`를 1:1로 연결한다(원격 Eyes와 별도 분할기를 조합한 경우는 독립 실행).
- **의미 분석** — 외부 서비스 호출은 기본적으로 꺼져 있다. 외부 API는 명시적으로 활성화하고 외부 전송도 허용해야 하며, 로컬 OpenAI 호환 VLM(`provider: local`, 루프백 `base_url`)은 호스트 외부로 프레임을 보내지 않고 사용할 수 있다. 이전 프레임의 결과가 유효기간 안에 재사용될 수 있으므로 원본 프레임 ID를 확인한다.
- **출력 상태** — CLI와 GUI 라이브 모드는 출력을 비동기 큐로 독립 처리한다. 영상 출력이 실패해도 JSONL·SQLite 기록은 계속될 수 있다. RTSP 어댑터 성공은 로컬 버퍼 수락까지 의미하며, 최종 수신 확인은 별도로 수행한다.

## 공유 Eyes와 개인정보

Eyes는 검출 모델을 공유하고 클라이언트마다 하나의 진행 중 요청을 허용한다. 현재는 단일 워커와 크기가 제한된 큐를 이용한다. 같은 호스트의 신뢰하는 사설망에서만 사용하며, 최대 4K 면적(`4096×2160`)까지 원시 BGR 또는 선택적 JPEG 압축(`vision.remote_encoding: jpeg`)으로 전송할 수 있다. 원시 1080p BGR 프레임 한 장은 약 6.22 MB이므로 고해상도 다중 스트림에서는 JPEG 모드를 권장한다.

Eyes를 직접 실행하려면 모델 의존성과 `.[eyes,vision]`을 설치하고, 서버와 Misa CLI에 같은 `MISA_EYES_TOKEN`을 설정한다. 같은 호스트에서 `uvicorn misa.eyes:main --factory --host 127.0.0.1 --port 8000`을 실행한 뒤 Misa YAML의 `vision.remote_url`을 `http://127.0.0.1:8000`으로 지정한다. 서버와 CLI에 같은 `vision.model`을 지정한다.

JSONL, 이미지, 객체별 잘라낸 이미지, 크롭된 마스크 PNG, SQLite 파일(`frame_result` 및 `detection_event` 인덱스 테이블)은 각각 보존 범위를 정한다. GUI에서는 결과 삭제(`DELETE /api/results/{uid}`)와 `MISA_GUI_MAX_SESSIONS` 자동 정리를 지원한다. 모바일에 처리 영상을 제공할 경우 Ringo의 보호된 재생 경로로 전달하는 것이 후속 목표다.

## 후속 과제와 인수 시험

1. 검출·추적·분할·의미 분석을 객체별 이벤트로 확장한다. 같은 종류의 객체 두 개가 교차하거나 가려질 때 대응이 불명확하면 미확정 상태로 보존한다.
2. 서로 다른 두 스트림에서 Eyes 하나를 공유하고 한 스트림만 다른 Eyes로 이관한다. 모델 메모리 사용량, 입력 드롭률, 추론 지연, 수신 측 p95 지연과 추적 연속성을 기록한다.
3. 입력 단절(지수 백오프 재연결 및 트랙커 리셋), Eyes 장애, 영상 출력만 실패한 경우를 구분해 확인한다. CLI 장기 저장 용량 관리와 출력별 복구 상태는 추가 검증 대상이다.
4. 공유 메모리와 추론 스케줄링은 실제 복사 비용과 큐 대기를 측정한 후 도입 여부를 판단한다.

[현재 구현 범위](IMPLEMENTATION.md) · [Ringo의 기밀성 목표](https://github.com/taegyu-heo-bigstar/ringo/blob/dev/docs/SINGLE-HOST.ko.md)
