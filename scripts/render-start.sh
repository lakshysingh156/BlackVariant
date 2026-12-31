#!/bin/sh
set -eu

exec uvicorn blackvariant.api.app:create_app --factory \
  --host 0.0.0.0 \
  --port "${PORT:-10000}" \
  --timeout-graceful-shutdown 20
