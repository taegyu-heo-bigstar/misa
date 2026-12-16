# Misa version management — VMC-001

Root `VERSION` is 0.0.1. `python scripts/sync-version.py --write` synchronizes approved changes; check mode gates CI. `misa --version`, `misa.__version__`, package metadata and `misa version --json` report version without loading a model. CLI metadata identifies the CLI, not a running Eyes process. Eyes `GET /version` requires the existing bearer token and remains inside the private network.

```sh
python scripts/build-version.py -f compose.yaml -f compose.watari.yaml --profile managed
docker compose -f compose.yaml -f compose.watari.yaml --profile managed up -d --no-build
```
Both managed roles use the same local image name (override MISA_IMAGE per deployment if needed). Direct builds leave revision unknown; use the wrapper to inject full Git SHA/dirty state. Inspect actual container Image ID, not its mutable tag. Recreating a shared Eyes requires operator approval, dependency and quarantine checks.
`misa.managed-config:1` is the existing exact three-key config and fingerprint; no field was added.
`misa.eyes-http:1` is the existing authenticated inference/health/models/metrics contract.
Ringo RTSP consumption declares `ringo.rtsp:1`. Named interface declarations are independent of product or model version and are not proof of compatibility.
The Eyes healthcheck emits bounded, structured queue/model telemetry for Watari Docker inspect. No token, raw log, model path or added network is exposed. Unsupported model identifiers cause unknown health instead of leaking paths.

The client compares Eyes declarations with the generated consumer contract. Unknown schemas, missing or malformed contract values and other component roles yield UNKNOWN. A valid different contract yields DECLARED_MISMATCH. Discovery remains advisory. Frame metadata schema versions and model versions are independent of VERSION.
