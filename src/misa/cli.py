"""CLI entry point."""
import argparse
import logging
import signal
from . import __version__
from .version import metadata
from ._product_version import ROLES
from .discovery import advertise, local_network
import json


def main(argv=None):
    parser = argparse.ArgumentParser(prog="misa")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("command", choices=["validate", "run", "version", "gui"])
    parser.add_argument("-c", "--config", default="configs/default.yaml")
    parser.add_argument("--json", action="store_true", help="structured version output")
    args = parser.parse_args(argv)
    if args.command == "version":
        print(json.dumps(metadata("misa-cli"),sort_keys=True) if args.json else __version__)
        return 0
    if args.json:
        parser.error("--json requires version")
    if args.command == "gui":
        import os
        import uvicorn
        from .gui.server import create_app
        host = "0.0.0.0" if os.getenv("MISA_CONTAINER_GUI") == "1" else "127.0.0.1"
        if os.getenv("MISA_SEPARATE_GUI_NETWORK") == "1":
            # The GUI must never listen on the shared media bridge.
            host = str(local_network("wtgui0").ip)
        uvicorn.run(create_app(), host=host, port=8765, access_log=False, proxy_headers=False)
        return 0
    from .config import load_config
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        config = load_config(args.config)
        from .managed import apply_managed_config
        config, fingerprint = apply_managed_config(config)
    except Exception as exc:
        logging.error("invalid configuration (%s); check config file", type(exc).__name__)
        return 2
    if args.command == "validate":
        print("configuration valid")
        return 0
    from .application import MisaApplication
    from .media import GStreamerInputAdapter, VideoOutputAdapter
    from .output import MetadataOutputAdapter, OutputRouter, ImageOutputAdapter, SQLiteOutputAdapter
    from .processing import ByteTrackAdapter, PipelineEngine
    from .providers import UltralyticsMisa
    from .shared_inference import RemoteDetectionMisa
    from .segmentation import YOLOSegMisa
    from .semantic import RemoteMisa, AsyncInferenceManager
    provider = RemoteDetectionMisa(config.vision) if config.vision.remote_url else UltralyticsMisa(config.vision)
    tracker = ByteTrackAdapter(config.vision.track_buffer) if config.vision.tracking else None
    segmenter = YOLOSegMisa(config.segmentation) if config.segmentation.enabled else None
    semantic = None
    if config.semantic.enabled:
        sc = config.semantic
        semantic = AsyncInferenceManager(RemoteMisa(sc), sc.interval_seconds, sc.ttl_seconds, sc.queue_size)
    adapters = []
    if config.output.uri is not None:
        adapters.append(VideoOutputAdapter(config.output))
    if config.output.metadata is not None:
        adapters.append(MetadataOutputAdapter(config.output.metadata))
    if config.output.image_dir is not None:
        adapters.append(ImageOutputAdapter(config.output.image_dir, config.output.image_interval_seconds))
    if config.output.sqlite_path is not None:
        adapters.append(SQLiteOutputAdapter(config.output.sqlite_path))
    app = MisaApplication(GStreamerInputAdapter(config.input),
                          PipelineEngine(provider, tracker, segmenter, semantic),
                          OutputRouter(adapters, config.output.queue_size, managed_fingerprint=fingerprint),
                          config.frame_queue_size)
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: app.stop())
    with advertise("misa", __version__, ROLES["misa-misa"]["ringo.rtsp"]):
        return app.run()


if __name__ == "__main__":
    raise SystemExit(main())
