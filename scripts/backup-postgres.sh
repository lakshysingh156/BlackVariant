#!/usr/bin/env bash
# Dump the Blackvariant PostgreSQL database in custom format and write a SHA-256 sidecar.
#
# Modes (BV_BACKUP_MODE):
#   local   Use pg_dump with BV_DATABASE_URL or DATABASE_URL (default).
#   docker  Run pg_dump inside the Compose "postgres" service (no host PostgreSQL tools needed).
set -euo pipefail

usage() {
	cat <<'USAGE'
Usage: scripts/backup-postgres.sh [OUTPUT_DIR]

Environment:
  BV_BACKUP_MODE   local or docker (default: local)
  BV_DATABASE_URL  PostgreSQL URL for local mode (DATABASE_URL is also accepted)
  BACKUP_DIR       Default output directory when no argument is given (default: backups)
  COMPOSE_POSTGRES_SERVICE  Compose service name in docker mode (default: postgres)
  COMPOSE_FILE             Compose file(s) passed through to docker compose in docker mode
  COMPOSE_ENV_FILE         Optional --env-file passed to docker compose in docker mode
  POSTGRES_USER    Database user in docker mode (default: blackvariant)
  POSTGRES_DB      Database name in docker mode (default: blackvariant)

Exit codes: 0 success, 2 invalid usage or missing tooling, 1 dump failure.
USAGE
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
	usage
	exit 0
fi
if [[ $# -gt 1 ]]; then
	usage >&2
	exit 2
fi

mode="${BV_BACKUP_MODE:-local}"
out_dir="${1:-${BACKUP_DIR:-backups}}"

case "$mode" in
local)
	db_url="${BV_DATABASE_URL:-${DATABASE_URL:-}}"
	if [[ -z "$db_url" ]]; then
		echo "error: BV_DATABASE_URL (or DATABASE_URL) must be set for local backups." >&2
		exit 2
	fi
	if ! command -v pg_dump >/dev/null 2>&1; then
		echo "error: pg_dump was not found. Install PostgreSQL 16 client tools or set BV_BACKUP_MODE=docker." >&2
		exit 2
	fi
	;;
docker)
	if ! command -v docker >/dev/null 2>&1; then
		echo "error: docker was not found for BV_BACKUP_MODE=docker." >&2
		exit 2
	fi
	;;
*)
	echo "error: BV_BACKUP_MODE must be 'local' or 'docker', got '$mode'." >&2
	exit 2
	;;
esac

umask 077
mkdir -p "$out_dir"
timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
target="$out_dir/blackvariant-${timestamp}.dump"
tmp="$target.tmp"
trap 'rm -f "$tmp"' EXIT

if [[ -e "$target" ]]; then
	echo "error: backup $target already exists; retry in a second." >&2
	exit 2
fi

if [[ "$mode" == "local" ]]; then
	pg_dump --format=custom --no-owner --no-privileges --dbname "$db_url" --file "$tmp"
else
	service="${COMPOSE_POSTGRES_SERVICE:-postgres}"
	pg_user="${POSTGRES_USER:-blackvariant}"
	pg_db="${POSTGRES_DB:-blackvariant}"
	compose_cmd=(docker compose)
	if [[ -n "${COMPOSE_ENV_FILE:-}" ]]; then
		compose_cmd+=(--env-file "$COMPOSE_ENV_FILE")
	fi
	"${compose_cmd[@]}" exec -T "$service" pg_dump \
		--username "$pg_user" --dbname "$pg_db" \
		--format=custom --no-owner --no-privileges >"$tmp"
fi

if [[ ! -s "$tmp" || "$(head -c 5 "$tmp")" != "PGDMP" ]]; then
	echo "error: pg_dump did not produce a valid custom-format archive." >&2
	exit 1
fi

sha256_file() {
	if command -v sha256sum >/dev/null 2>&1; then
		sha256sum "$1" | awk '{print $1}'
	elif command -v shasum >/dev/null 2>&1; then
		shasum -a 256 "$1" | awk '{print $1}'
	elif command -v openssl >/dev/null 2>&1; then
		openssl dgst -sha256 "$1" | awk '{print $NF}'
	else
		echo "error: no SHA-256 tool found (sha256sum, shasum or openssl)." >&2
		return 1
	fi
}

mv "$tmp" "$target"
chmod 600 "$target"
digest="$(sha256_file "$target")"
printf '%s  %s\n' "$digest" "$(basename "$target")" >"$target.sha256"
chmod 600 "$target.sha256"

bytes="$(wc -c <"$target" | tr -d ' ')"
echo "backup written: $target (${bytes} bytes)"
echo "sha256: $digest"
