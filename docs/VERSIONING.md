# Misa version management — VMC-001

Root `VERSION` is 0.0.2. `python scripts/sync-version.py --write` synchronizes approved changes; check mode gates CI. `misa --version`, `misa.__version__`, package metadata and `misa version --json` report version without loading a model. CLI metadata identifies the CLI, not a running Eyes process. Eyes `GET /version` requires the existing bearer token and remains inside the private network.

```sh
python scripts/build-version.py --profile gui
docker compose --profile gui up -d --no-build misa-gui
```
Compose uses the same local runtime image for the CLI and GUI. Set `MISA_IMAGE` to override the image name. The wrapper injects the full Git SHA and dirty state. On a direct build the revision defaults to unknown. Inspect the running container's image ID when identifying its build.

`misa.eyes-http:1` is the existing authenticated inference/health/models/metrics contract.
Ringo RTSP consumption declares `ringo.rtsp:1`. Named interface declarations are independent of product or model version and are not proof of compatibility.

The client compares Eyes declarations with the generated consumer contract. Unknown schemas, missing or malformed contract values and other component roles yield UNKNOWN. A valid different contract yields DECLARED_MISMATCH. Discovery remains advisory. Frame metadata schema versions and model versions are independent of VERSION.
