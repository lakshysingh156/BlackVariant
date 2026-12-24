#!/usr/bin/env bash
# Restore a Blackvariant custom-format dump, refusing unverified or unconfirmed overwrites.
set -euo pipefail

usage() {
	cat <<'USAGE'
Usage: scripts/restore-postgres.sh BACKUP_FILE [--yes]

Refuses to run unless the file starts with the PostgreSQL custom-format magic (PGDMP),
matches its .sha256 sidecar when present, and the overwrite is confirmed interactively
(typing "restore") or with --yes. Prefer restoring while API and web containers are stopped.

Environment:
  BV_BACKUP_MODE   local or docker (default: local)
  BV_DATABASE_URL  PostgreSQL URL for local restores (DATABASE_URL is also accepted)
  COMPOSE_POSTGRES_SERVICE  Compose service name in docker mode (default: postgres)
  COMPOSE_FILE             Compose file(s) passed through to docker compose in docker mode
  COMPOSE_ENV_FILE         Optional --env-file passed to docker compose in docker mode
  POSTGRES_USER    Database user in docker mode (default: blackvariant)
  POSTGRES_DB      Database name in docker mode (default: blackvariant)

Exit codes: 0 success, 2 invalid input/precondition, 1 cancelled or restore failure.
USAGE
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
	usage
	exit 0
fi

file=""
assume_yes=0
for arg in "$@"; do
	case "$arg" in
	--yes | -y) assume_yes=1 ;;
	-h | --help)
		usage
		exit 0
		;;
	-*)
		echo "error: unknown option $arg" >&2
		exit 2
		;;
	*)
		if [[ -n "$file" ]]; then
			echo "error: only one backup file may be supplied." >&2
			exit 2
		fi
		file="$arg"
		;;
	esac
done

if [[ -z "$file" ]]; then
	usage >&2
	exit 2
fi
if [[ ! -f "$file" || ! -s "$file" ]]; then
	echo "error: backup file does not exist or is empty: $file" >&2
	exit 2
fi
if [[ "$(head -c 5 "$file")" != "PGDMP" ]]; then
	echo "error: $file is not a PostgreSQL custom-format dump (missing PGDMP header)." >&2
	exit 2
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

if [[ -f "$file.sha256" ]]; then
	expected="$(awk 'NR == 1 {print $1}' "$file.sha256")"
	actual="$(sha256_file "$file")"
	if [[ -z "$expected" || "$expected" != "$actual" ]]; then
		echo "error: checksum mismatch for $file (expected ${expected:-<missing>}, got $actual)." >&2
		exit 2
	fi
	echo "checksum verified: $actual"
fi

mode="${BV_BACKUP_MODE:-local}"
case "$mode" in
local)
	db_url="${BV_DATABASE_URL:-${DATABASE_URL:-}}"
	if [[ -z "$db_url" ]]; then
		echo "error: BV_DATABASE_URL (or DATABASE_URL) must be set for local restores." >&2
		exit 2
	fi
	if ! command -v pg_restore >/dev/null 2>&1; then
		echo "error: pg_restore was not found. Install PostgreSQL 16 client tools or set BV_BACKUP_MODE=docker." >&2
		exit 2
	fi
	target_label="database from BV_DATABASE_URL"
	;;
docker)
	if ! command -v docker >/dev/null 2>&1; then
		echo "error: docker was not found for BV_BACKUP_MODE=docker." >&2
		exit 2
	fi
	service="${COMPOSE_POSTGRES_SERVICE:-postgres}"
	pg_user="${POSTGRES_USER:-blackvariant}"
	pg_db="${POSTGRES_DB:-blackvariant}"
	target_label="database '$pg_db' in Compose service '$service'"
	;;
*)
	echo "error: BV_BACKUP_MODE must be 'local' or 'docker', got '$mode'." >&2
	exit 2
	;;
esac

if [[ "$assume_yes" -ne 1 ]]; then
	if [[ ! -t 0 ]]; then
		echo "error: refusing to restore non-interactively without --yes." >&2
		exit 2
	fi
	printf "This will OVERWRITE the %s with %s.\nType 'restore' to continue: " \
		"$target_label" "$file" >&2
	read -r answer
	if [[ "$answer" != "restore" ]]; then
		echo "restore cancelled; nothing was changed." >&2
		exit 1
	fi
fi

if [[ "$mode" == "local" ]]; then
	pg_restore --clean --if-exists --no-owner --no-privileges --single-transaction \
		--exit-on-error --dbname "$db_url" "$file"
else
	compose_cmd=(docker compose)
	if [[ -n "${COMPOSE_ENV_FILE:-}" ]]; then
		compose_cmd+=(--env-file "$COMPOSE_ENV_FILE")
	fi
	"${compose_cmd[@]}" exec -T "$service" pg_restore --clean --if-exists --no-owner \
		--no-privileges --single-transaction --exit-on-error \
		--username "$pg_user" --dbname "$pg_db" <"$file"
fi

echo "restore completed into $target_label"
