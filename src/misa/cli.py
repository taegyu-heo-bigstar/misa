"""CLI entry point."""
import argparse
import logging
import signal
from . import __version__
from .application import MisaApplication
from .config import load_config
from .media import GStreamerInputAdapter, VideoOutputAdapter
from .output import MetadataOutputAdapter, OutputRouter, ImageOutputAdapter, SQLiteOutputAdapter
from .processing import ByteTrackAdapter, PipelineEngine
from .providers import UltralyticsMisa
from .shared_inference import RemoteDetectionMisa
from .segmentation import YOLOSegMisa
from .semantic import RemoteMisa, AsyncInferenceManager


def main(argv=None):
    parser = argparse.ArgumentParser(prog="misa")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("command", choices=["validate", "run"])
    parser.add_argument("-c", "--config", default="configs/default.yaml")
    args = parser.parse_args(argv)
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
                          OutputRouter(adapters, config.output.queue_size), config.frame_queue_size)
    app.managed_fingerprint = fingerprint
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: app.stop())
    return app.run()


if __name__ == "__main__":
    raise SystemExit(main())
