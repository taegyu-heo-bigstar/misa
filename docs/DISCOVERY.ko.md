# Ringo 자동 탐색과 영상 입력

## 두 프로젝트만 연결

[먼저 Ringo의 전용 RTSP와 탐색](https://github.com/taegyu-heo-bigstar/ringo/blob/dev/docs/DISCOVERY.ko.md)을 설정한다. Misa 저장소 루트에서 GUI를 실행한다.

```bash
export MISA_ID=misa-01 MISA_DISPLAY_NAME=현관분석
scripts/discovery-compose.sh up -d --build misa-gui
```

1. [Misa GUI](http://127.0.0.1:8765)에서 **새 분석 → 실시간 스트림 → Ringo 자동 탐색**을 누른다. `POST /api/discovery`는 로컬 GUI의 요청 검사를 사용한다.
2. 이름과 ID를 대조하고 **주소 선택**을 누른다. Ringo ID가 Docker DNS에서 응답 출발지 하나로 해석되고 RTSP 규격이 일치해야 한다. ID가 중복되면 중복을 해결하고 다시 탐색한다.
3. 선택 시 이전 자격 증명을 비우고 `rtsp://ringo-01:8554/live/camera-1` 형식의 주소를 만든다. 사용자가 읽기 전용 계정 정보를 입력하고 **연결 검사**를 눌러야 첫 프레임을 요청한다. 미리보기를 확인한 뒤 분석 및 출력 설정을 진행한다.
4. GUI는 전용망에서 HTTP를 수신하지 않는다. 수동 RTSP 입력과 파일 분석은 그대로 사용할 수 있다. CLI는 `scripts/discovery-compose.sh --profile engine up -d --build misa`로 실행할 때 응답만 제공한다. 입력은 기존 설정 파일을 따른다.

## 네트워크와 신뢰 범위

같은 PC의 Linux Docker Engine과 Docker Compose 2.36 이상을 사용한다. 기본 실행에서는 탐색을 끈다. `scripts/discovery-compose.sh`가 내부 브리지 `watari-media`를 준비하고, 같은 이름의 외부 연결망이나 다른 드라이버가 있으면 중단한다. 네트워크는 여러 프로젝트가 공유하므로 종료 시 삭제하지 않는다. 탐색 전용 설정을 적용한 컨테이너에서만 `wtmedia0` 인터페이스를 사용한다. Docker의 포트 게시 설정에 UDP 포트를 추가하지 않는다.

- 화면에서 탐색을 누르면 동일한 임의 요청 ID로 두 번 질의한다. 응답 대기 시간은 각 450ms다. 응답은 요청한 주소와 포트에만 보낸다. 다른 서브넷의 응답, 오래된 요청 ID, 예상 밖의 필드나 512바이트 초과 패킷은 무시한다.
- 이 프로토콜은 실행 중인 서비스의 자기 신고를 전달한다. **응답은 신원 증명이나 영상 재생 보장이 아니다.** 표시 이름에 주소나 비밀 정보를 넣지 않는다. 영상, 키, 비밀번호, 토큰과 접속 URL은 UDP로 보내지 않는다. 전용망에는 신뢰하는 컨테이너만 연결한다. 내부 RTSP와 Eyes HTTP는 평문이다.
- 탐색 ID는 영문자로 시작하는 1~63자의 영문·숫자·하이픈으로 정한다. 대소문자만 다른 ID도 중복으로 취급한다. 표시 이름은 인쇄 가능한 48자 이내다. 이름과 ID는 서로 다른 항목이다.
- `WATARI_DISCOVERY=0`을 지정하고 같은 명령으로 다시 기동하면 탐색 송수신을 끈다. 미디어망과 수동 RTSP 입력은 사용할 수 있다. 독립 실행으로 돌아가려면 같은 스크립트로 기존 구성을 내리고 기본 Compose로 다시 기동한다.
