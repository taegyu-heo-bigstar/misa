# Watari managed integration (preview)

Default compose and local model path remain unchanged. The opt-in compose.watari.yaml adds separate misa-misa and shinigami-eyes services, shared internal HTTP detection, bounded FIFO (16), one active request per client, a 500ms queue wait and per-client local tracking. No external inference API is used. Detection only is shared; managed mode disables segmentation. A failed remote inference drops the frame instead of killing the video loop. Model weights must be provisioned/warmed first; actual model and camera throughput remain unverified.

Ringo and Eyes aliases must match `[A-Za-z0-9][A-Za-z0-9-]{0,62}`. Use a private Docker bridge named watari-media, distinct IDs and a strong shared MISA_EYES_TOKEN. No Eyes port is published. Ringo source uses a read-only RTSP account supplied via environment; Watari stores the alias not credentials. External RTSP inputs are supported without inline credentials. Managed config is a directory mount; the file named <MISA_ID>.json must exist before registration (start with {}). Create the managed containers without starting, start/warm Eyes and MediaMTX, register full Docker IDs via Core, then set the connection; Runtime starts Misa and waits for a fresh processed-frame health fingerprint. If unavailable, it fails and attempts rollback. Each Misa instance needs its own output volume/output path; run separate Compose projects or configure per-instance sinks to avoid collisions. Never expose private RTSP or Eyes HTTP to untrusted networks. TLS/VPN is needed across untrusted network boundaries.

```sh
docker network create --internal --label watari.security_isolatable=true watari-media
export WATARI_CONFIG_DIR=/absolute/path/to/watari/managed-configs
export MISA_ID=misa-01 EYES_ID=eyes-01
mkdir -p "$WATARI_CONFIG_DIR"
printf '{}' > "$WATARI_CONFIG_DIR/$MISA_ID.json"
# export MISA_EYES_TOKEN, RINGO_RTSP_USER, RINGO_RTSP_PASSWORD securely
docker compose -f compose.yaml -f compose.watari.yaml --profile managed up -d mediamtx shinigami-eyes
docker compose -f compose.yaml -f compose.watari.yaml --profile managed create misa-misa
```

Managed connection schema: {"ringo_id":"ringo-01","video_url":null,"eyes_id":"eyes-01"} or external video_url with ringo_id null. Config is SHA-256 fingerprinted; the Docker healthcheck prints the fingerprint only after the primary output adapter accepts a processed frame. RTSP takes priority when configured. A secondary JSONL sink cannot keep a failed video output healthy. The marker expires after 10 seconds and is cleared when the primary worker exits. Confirm downstream reception separately. The 25s Watari verification window may be too short on slower hosts; warm services before connecting. All actual end-to-end video and model tests remain to be run.

Version contract and inspection: [VERSIONING.md](VERSIONING.md).
