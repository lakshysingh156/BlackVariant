#!/bin/sh
set -eu

alembic upgrade head

if [ -n "${BV_DEMO_PASSWORD:-}" ]; then
  demo_email="${BV_DEMO_EMAIL:-viewer@blackvariant.dev}"
  demo_role="${BV_DEMO_ROLE:-viewer}"
  demo_slug="${BV_PUBLIC_READ_PROJECT_SLUG:-blackvariant}"
  printf '%s\n' "$BV_DEMO_PASSWORD" | bv demo seed \
    --email "$demo_email" \
    --slug "$demo_slug" \
    --role "$demo_role" \
    --password-stdin
fi

exec uvicorn blackvariant.api.app:create_app --factory \
  --host 0.0.0.0 \
  --port "${PORT:-10000}" \
  --timeout-graceful-shutdown 20
