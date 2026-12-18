# Implementation status — 0.0.1

Development preview on dev. The SRS and design documents remain target specifications, not claims of verified implementation.

| Requirement | Code status |
|---|---|
| GUI-01 to GUI-06 | [Local GUI](design/UID.md) with a single job, H.264 MP4 or RTSP, paired previews, object inspection, file pause/resume, output history, playback and downloads |
| FR-CTL | CLI validate/run, SIGINT/SIGTERM, lifecycle and logs |
| FR-INP | GStreamer RTSP/H.264 appsink, frame metadata, bounded drop-oldest capture |
| FR-PLN | Fixed sequential detection/tracking and optional stages, injected adapters; no general DAG/registry yet |
| FR-INF / FR-LOC | DetectionMisa, UltralyticsMisa, ShinigamiEye; no ONNX implementation or arbitrary runtime selection yet |
| FR-PRC-DET / FR-PRC-TRK | YOLO prediction, independent ByteTrack adapter and session-local track mapping |
| FR-PRC-SEG | Optional YOLO-Seg polygon masks; SAM2 and prompt-based tracking not implemented |
| FR-PRC-SEM / FR-API | Optional OpenAI/Gemini whole-frame async semantic inference with bounded pending work, opt-in, timeout/TTL; no local Qwen or retry policy yet |
| FR-RES | Frame/session identifiers and latest non-expired semantic result with original frame reference |
| FR-VID / FR-DAT | RTSP output and JSONL via independent bounded workers |
| FR-IMG | Optional sampled frames, detected crops and polygon-masked PNG files |
| FR-EVT | Runtime error and status logs only; structured event output not implemented |
| FR-MON | Processing count/FPS, capture drops/queue depth, rolling p95 to output enqueue, output worker error/drop stats |
| FR-STG | Optional SQLite frame-result snapshots; not the full relational ERD |
| FR-INP-REC | Timeout/EOS/error detection; automatic reconnect not implemented |
| FR-EXT | Injection seams for adapters; plugin discovery and DAG not implemented |

## GUI execution boundaries

- Run `misa gui` on the analysis PC. The server is a single-user workstation with no login. Keep host port 8765 on loopback. Do not expose it through a proxy. `MISA_CONTAINER_GUI=1` is reserved for the Compose port mapping. The GUI locks its own storage root and uses independent per-job settings. With `MISA_MANAGED_CONFIG` set it shows a management notice and denies video, job and history access. It does not replace the Watari-managed CLI worker.
- The GUI uses [PyAV](../src/misa/gui/video.py) for media and the same [inference stages](../src/misa/processing.py) as the CLI. The Compose image targets CPU. Native installs can also select CUDA device 0 or MPS if PyTorch detects them. Model names are restricted to the GUI choices. Source video is limited to H.264 up to 4096 × 2160 pixels by area. Video output requires even dimensions. Input audio is ignored.
- Uploads use temporary local copies. Unused drafts expire after one hour. Results persist under `output/gui/<name>_<id>/` until removed by the operator. One storage root is available. The GUI checks write access and a 16 MiB free-space reserve, which cannot guarantee space for a complete run. Downloads are additional copies. Result files may contain sensitive frames or metadata. No at-rest encryption is provided.
- The file loop observes backpressure, keeps source timestamps and publishes finalized artifacts after closing their writers. RTSP capture uses a two-frame drop-oldest queue. Writers run sequentially per frame and isolate failures. Slow outputs can still increase live drops. Destination connectivity is known on first publish. Input connection failures may have a shared error message. File processing with RTSP output is paced by the input timeline.
- Inference p95 in this UI ends before output writes. A paused live preview freezes display only. The object view uses one immutable preview pair and reports any available semantic response with its reference frame. External analysis requires per-run consent and an environment key. Responses arriving after the last frame are not appended to finished files.
- [GUI tests](../tests/test_gui.py) cover variable timestamps, API access, pause, stop, restart, independent file failure and range downloads. The tests use a deterministic detector. No model weights, user video or real API keys are included.

## Verification and limitations
- Model-independent pytest and compileall/CLI validation are configured in GitHub Actions. See the actual workflow result for the tested commit.
- RTSP/GStreamer/MediaMTX integration, Docker image build, real YOLO/ByteTrack and remote provider calls require runtime verification. No 1080p/FPS/p95 performance claims.
- Output fps sets advertised caps and nominal duration; it is not a guaranteed rate controller. ByteTrack ages in processed frames; elapsed-time tracking compensation remains TODO.
- Optional segmentation invokes a second model on the real-time path and may reduce FPS. Polygon masks are not lossless original raster masks.
- Semantic tasks send the whole JPEG frame, not per-object crops. Results are free-text within a structured envelope. No API retry or local VLM. Shutdown may wait for an in-flight HTTP call.
- Output worker failures disable the affected worker. No automatic restart, retention or disk quota yet. Runtime logs are not an external status API.
- Physical storage is a simplified snapshot table, and many logical ERD entities remain in memory or unimplemented.
- Dependencies are bounded but not locked; Docker CPU baseline and MediaMTX major tag are provisional. GPU packaging and dependency/license audit remain TODO.
- Existing design documents are preserved; implementation intentionally does not claim all planned classes, functions or requirements are complete.

## References
[Ultralytics detection](https://docs.ultralytics.com/tasks/detect/), [BYTETracker API](https://docs.ultralytics.com/reference/trackers/byte_tracker/), [GStreamer appsrc/appsink](https://gstreamer.freedesktop.org/documentation/application-development/advanced/pipeline-manipulation.html), [MediaMTX](https://mediamtx.org/docs/kickoff/introduction).
