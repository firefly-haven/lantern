# Development

Run all commands from `software/`.

## Install

The locked frontend development dependencies require Node.js 22.12 or newer.

```bash
cp config/lantern.example.yaml config/lantern.yaml
uv sync --dev
npm --prefix frontend ci
```

## Test and build

```bash
uv run pytest -q
npm --prefix frontend test
npm --prefix frontend run check
npm --prefix frontend run build
```

## Run

```bash
uv run uvicorn lantern.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Verify in a second terminal:

```bash
curl -fsS http://127.0.0.1:8000/api/health
```

## Development helper

`scripts/dev.sh` installs/synchronizes dependencies, builds the frontend, and starts Uvicorn on `0.0.0.0:${PORT:-8000}`. Binding to all interfaces exposes the unauthenticated control API to reachable networks; use it only on an appropriate trusted network.

## Test boundaries

Backend tests use an in-process ASGI client and do not require an attached IMU. Frontend tests exercise state reduction. Hardware, projector, kiosk, reboot, and network-path claims require separate target-device verification.
