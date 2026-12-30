# Implementation status — 0.0.2

Development preview on dev. The SRS and design documents remain target specifications, not claims of verified implementation.

| Requirement | Code status |
|---|---|
| GUI-01 to GUI-06 | [Local GUI](design/UID.md) with a single job, H.264 MP4 or RTSP, binary JPEG previews, object inspection, file pause/resume, async live output sinks, output history, playback, downloads and deletion (`DELETE /api/results/{uid}`) |
| FR-CTL | CLI validate/run, SIGINT/SIGTERM, lifecycle and logs |
| FR-INP | GStreamer RTSP/H.264 appsink, frame metadata, bounded drop-oldest capture |
| FR-PLN | Fixed sequential detection/tracking and optional stages, single-pass local YOLO-Seg + detection, injected adapters; no general DAG/registry yet |
| FR-INF / FR-LOC | DetectionMisa, UltralyticsMisa, YOLOSegMisa, ShinigamiEye, RemoteDetectionMisa (raw BGR or JPEG up to 4K area); no ONNX implementation yet |
| FR-PRC-DET / FR-PRC-TRK | YOLO prediction, independent ByteTrack adapter and session-local track mapping (reset on stream reconnect) |
| FR-PRC-SEG | Optional YOLO-Seg polygon masks with single-pass detection + `detection_id`/`local_track_id` 1:1 linkage and `image_size`; SAM2 not implemented |
| FR-PRC-SEM / FR-API | Optional OpenAI/Gemini or local OpenAI-compatible VLM (`base_url`) whole-frame async semantic inference with bounded pending work, loopback-safe policy, timeout/TTL; no retry policy yet |
| FR-RES | Frame/session identifiers and latest non-expired semantic result with original frame reference |
| FR-VID / FR-DAT | RTSP output and JSONL via independent bounded workers |
| FR-IMG | Optional sampled frames, detected crops and bounding-box-cropped polygon-masked PNG files |
| FR-EVT | Runtime error and status logs only; structured event output not implemented |
| FR-MON | Processing count/FPS, capture drops/queue depth, reconnect counts, rolling p95 to output enqueue, output worker error/drop stats |
| FR-STG | Optional SQLite batched frame-result snapshots plus indexed `detection_event` table; not the complete logical ERD |
| FR-INP-REC | Timeout/EOS/error detection with bounded exponential-backoff RTSP reconnect and post-reconnect tracker reset |
| FR-EXT | Injection seams for adapters; plugin discovery and DAG not implemented |

## GUI execution boundaries

- Run `misa gui` on the analysis PC. The server is a single-user workstation with no login. Keep host port 8765 on loopback. Do not expose it through a proxy. `MISA_CONTAINER_GUI=1` is reserved for the Compose port mapping. The GUI locks its own storage root and uses independent per-job settings.
- The GUI uses [PyAV](../src/misa/gui/video.py) for media and the same [inference stages](../src/misa/processing.py) as the CLI. The Compose image targets CPU. Native installs can also select CUDA device 0 or MPS if PyTorch detects them. Model names are restricted to the GUI choices. Source video is limited to H.264 up to 4096 × 2160 pixels by area. Video output requires even dimensions. Input audio is ignored.
- Uploads use temporary local copies. Unused drafts expire after one hour. Results persist under `output/gui/<name>_<id>/` until removed by the operator (`DELETE /api/results/{uid}`) or pruned via `MISA_GUI_MAX_SESSIONS`. One storage root is available. The GUI checks write access and a 16 MiB free-space reserve, which cannot guarantee space for a complete run. Downloads are additional copies. Result files may contain sensitive frames or metadata. No at-rest encryption is provided.
- The file loop observes backpressure, keeps source timestamps and publishes finalized artifacts after closing their writers. RTSP capture uses a two-frame drop-oldest queue with bounded exponential-backoff reconnect. Live output sinks run asynchronously on bounded queues so slow destinations do not block live inference; live input drops do not mark a cleanly stopped live session as `partial`. Destination connectivity is known on first publish. Input connection failures may have a shared error message. File processing with RTSP output is paced by the input timeline.
- Inference p95 in this UI ends before output writes. Monitor previews are served as cached binary JPEGs (`/api/preview/{uid}/{kind}.jpg`) rather than inline Base64 JSON. A paused live preview freezes display only; the object view reuses the loaded frame image when available and reports any available semantic response with its reference frame. External analysis requires per-run consent and an environment key; loopback local VLM endpoints (`provider: local`) do not send frames off-host. Responses arriving after the last frame are not appended to finished files.
- [GUI tests](../tests/test_gui.py) cover variable timestamps, API access, pause, stop, restart, live drops, reconnect, async sink isolation, binary previews, result deletion/pruning, local VLM validation, independent file failure and range downloads. The tests use a deterministic detector. No model weights, user video or real API keys are included.

## Verification and limitations
- The Core tests workflow checks version declarations, runs model-independent pytest (including Eyes raw/JPEG round-trips, single-pass segmentation linkage, reconnect, SQLite indexing and GUI workflows), and validates the default CLI configuration and Compose files when relevant inputs change. See the workflow result for the tested commit.
- RTSP/GStreamer/MediaMTX integration, Docker image build and remote cloud provider calls require runtime verification. No 1080p/FPS/p95 performance claims.
- Output fps sets advertised caps and nominal duration; it is not a guaranteed rate controller. ByteTrack ages in processed frames; elapsed-time tracking compensation remains TODO.
- Local segmentation runs as a single YOLO-Seg pass (avoiding double inference) and links masks to `detection_id`/`local_track_id`; polygon masks are not lossless original raster masks and exported mask PNGs are cropped to polygon bounding boxes.
- Semantic tasks send the whole JPEG frame, not per-object crops. Results are free-text within a structured envelope. No API retry yet. Shutdown may wait for an in-flight HTTP call.
- Output worker failures disable the affected worker. CLI has no automatic retention or disk quota yet (GUI supports manual deletion and `MISA_GUI_MAX_SESSIONS`). Runtime logs are not an external status API.
- Physical storage includes `frame_result` snapshots and an indexed `detection_event` table; full logical ERD normalization remains TODO.
- Dependencies are bounded but not locked; Docker CPU baseline and MediaMTX major tag are provisional. GPU packaging and dependency/license audit remain TODO.
- Existing design documents are preserved; implementation intentionally does not claim all planned classes, functions or requirements are complete.

## References
[Ultralytics detection](https://docs.ultralytics.com/tasks/detect/), [BYTETracker API](https://docs.ultralytics.com/reference/trackers/byte_tracker/), [GStreamer appsrc/appsink](https://gstreamer.freedesktop.org/documentation/application-development/advanced/pipeline-manipulation.html), [MediaMTX](https://mediamtx.org/docs/kickoff/introduction).
