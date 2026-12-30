#!/bin/sh
set -eu

migration_attempt=1
migration_attempts="${BV_MIGRATION_ATTEMPTS:-12}"
migration_delay="${BV_MIGRATION_RETRY_SECONDS:-5}"

while ! alembic upgrade head; do
  if [ "$migration_attempt" -ge "$migration_attempts" ]; then
    echo "Database migrations failed after ${migration_attempt} attempts" >&2
    exit 1
  fi
  echo "Database migration attempt ${migration_attempt}/${migration_attempts} failed; retrying in ${migration_delay}s" >&2
  migration_attempt=$((migration_attempt + 1))
  sleep "$migration_delay"
done

if [ -n "${BV_DEMO_PASSWORD:-}" ]; then
  demo_email="${BV_DEMO_EMAIL:-viewer@blackvariant.dev}"
  demo_role="${BV_DEMO_ROLE:-viewer}"
  demo_slug=blackvariant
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
