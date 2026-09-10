#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
uv sync --dev
npm --prefix frontend install
npm --prefix frontend run build
exec uv run uvicorn lantern.main:app --app-dir backend --host 0.0.0.0 --port "${PORT:-8000}"
