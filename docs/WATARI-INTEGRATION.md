# 이전 Watari 배포 전환

Misa의 Watari 관리 모드는 중단됐다. 기존 배포는 이전 체크아웃과 당시 사용한 Compose 옵션으로 중지한다. 결과를 보존하려면 중지할 때 볼륨 삭제 옵션을 사용하지 않는다.

새 배포에서는 `MISA_MANAGED_CONFIG`를 해제하고 [기본 설정](../configs/default.yaml)의 `input.uri` 또는 GUI에서 입력을 지정한다. Ringo 입력은 [전용 RTSP와 자동 탐색](DISCOVERY.ko.md)을 사용한다. 공유 Eyes가 필요한 CLI 배포는 [독립 Eyes 설정](SINGLE-HOST.ko.md#공유-eyes와-개인정보)을 참고한다.

[이전 관리 배포 문서](https://github.com/taegyu-heo-bigstar/misa/blob/5712fa3b5de5c20ce10323c6370bb9fbd3ac6978/docs/WATARI-INTEGRATION.md)
