# Operations runbook

How to deploy, bootstrap, back up, restore and maintain a Blackvariant
installation. Commands assume the repository root. Everything here uses the
same code paths and environment variables as local development.

## Production topology

`deploy/compose.production.yml` runs four services on one host:

- `web` - Caddy serving the built console on ports 80/443 (automatic HTTPS for
  `BV_DOMAIN`, HSTS, baseline headers, CSP on console routes) and proxying
  `/v1/*`, `/healthz`, `/readyz` to the API. It is the only service with
  published ports.
- `api` - the FastAPI process in a read-only, non-root container. Its entry
  command runs `alembic upgrade head` before starting Uvicorn.
- `postgres` - PostgreSQL 16 with a persistent volume, internal network only.
- `redis` - Redis 8 with append-only persistence and a password, internal
  network only. It holds login/write rate-limit counters and run-concurrency
  leases.

The server still never executes user agent code; replay happens in the user's
process or CI runner.

## Hosted Render Blueprint

The repository's Render Blueprint is live at
[blackvariant.onrender.com](https://blackvariant.onrender.com). To deploy your
own copy, click **Deploy to Render** in [docs/deploy-render.md](deploy-render.md).
`render.yaml` provisions the Docker image from `deploy/Dockerfile.render` plus
free PostgreSQL 16 and Key Value in one region, runs Alembic migrations at
start, and serves the built console (`BV_WEB_DIR`) and `/v1` on the same HTTPS
origin. Project data always requires authentication. Render free services spin
down after 15 idle minutes, free Postgres expires 30 days after creation and
free Key Value is in-memory; use the topology below or managed databases for
durable production.

## First production deploy

1. Point the DNS A/AAAA record for your console hostname at the server and open
   inbound TCP 80/443 (and UDP 443 for HTTP/3).
2. Create the production environment file (it is gitignored):

   ```bash
   cp deploy/env.production.example deploy/env.production
   openssl rand -hex 32   # POSTGRES_PASSWORD and REDIS_PASSWORD (run twice)
   python -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
   ```

   Put those values and your domain/email in `deploy/env.production`. Passwords
   must be URL-safe because Compose embeds them in container URLs. Leave
   `BV_TRUST_PROXY_HEADERS=true` and `BV_COOKIE_SECURE=true`; Caddy overwrites
   `X-Real-IP` and terminates TLS.
3. Validate and start:

   ```bash
   make prod-config
   make prod-up
   make prod-logs
   ```

4. Verify from the host:

   ```bash
   curl -fsS https://YOUR_DOMAIN/healthz
   curl -fsS https://YOUR_DOMAIN/readyz
   ```

   `readyz` checks PostgreSQL and Redis. Both endpoints are public and expose
   only readiness metadata.

## First account and project

There is no public signup. An operator creates the first account and grants a
project membership with the CLI inside the running API container.

```bash
COMPOSE="docker compose --env-file deploy/env.production -f deploy/compose.production.yml"

# Interactive hidden-password prompt:
$COMPOSE exec api bv users create --email owner@example.com --name "Initial Owner"

# Non-interactive, password on the first line of stdin:
printf '%s\n' "$BV_OWNER_PASSWORD" | $COMPOSE exec -T api bv users create \
  --email owner@example.com --name "Initial Owner" --password-stdin

$COMPOSE exec api bv projects create "My Project" --slug my-project
$COMPOSE exec api bv members add PROJECT_UUID --email owner@example.com --role owner
```

Passwords are never accepted as command-line arguments. Passwords must be at
least 12 characters and are stored as argon2id hashes. Roles are `owner`,
`member` and `viewer`; only `owner` can change project settings, manage members
or store provider secrets. API keys created with `bv keys create` continue to
authenticate CI as `member`.

To add more people: create the user, add the membership, then they sign in at
the console. To revoke access to a project, remove the membership. To force a
new password and invalidate every active browser session for a user:

```bash
printf '%s\n' "$NEW_PASSWORD" | $COMPOSE exec -T api bv users set-password \
  --email owner@example.com --password-stdin
```

`users list` and `members list PROJECT_UUID` show metadata only.

## Sample workspace seed

`bv demo seed` creates a deterministic workspace through the real repositories:
one account, four scenarios derived from the example refund/calendar YAML files,
two deterministic traces and six runs spread over the last 14 days: a passing
baseline, a refund regression, its recovered follow-up, a calendar regression,
an idempotency-guard candidate and a release candidate. It is safe to re-run.
The account membership defaults to `owner`; pass `--role viewer` to create a
read-only authenticated account.

```bash
printf '%s\n' "$WORKSPACE_PASSWORD" | $COMPOSE exec -T api bv demo seed \
  --email viewer@blackvariant.dev --slug blackvariant --role viewer \
  --password-stdin
```

The first run prints the project id and created counts; later runs report zeros
and `demo already seeded; nothing changed`. Use the printed email and chosen
password to sign in. If you want a second workspace, pass a different `--slug`
(and matching `--project-name`, optionally `--email`); the CLI will tell you
what already exists. There is no one-command reset: to start clean, restore a
backup or remove the workspace project through a database maintenance window.

## Google and GitHub sign-in

External sign-in is optional. Configure a provider with all three environment
variables; the service rejects partial configuration and callback URLs that do
not use the provider's exact callback path.

```bash
BV_GOOGLE_OAUTH_CLIENT_ID=<client-id>
BV_GOOGLE_OAUTH_CLIENT_SECRET=<secret>
BV_GOOGLE_OAUTH_REDIRECT_URI=https://console.example.com/v1/auth/oauth/google/callback

BV_GITHUB_OAUTH_CLIENT_ID=<client-id>
BV_GITHUB_OAUTH_CLIENT_SECRET=<secret>
BV_GITHUB_OAUTH_REDIRECT_URI=https://console.example.com/v1/auth/oauth/github/callback
```

Register the exact HTTPS callback URL in each provider's application settings.
For local development only, `http://localhost:<port>/v1/auth/oauth/<provider>/callback`
is accepted. Keep client secrets in the deployment secret manager; never put
them in the frontend or commit them.

The authorization-code flow uses a short-lived HttpOnly, SameSite=Lax state
cookie, constant-time state comparison, and PKCE. Provider calls use fixed
HTTPS endpoints with bounded timeouts. Google email verification and GitHub's
primary verified email are required. The verified email must match an existing
Blackvariant account; the first successful login links the stable provider
subject in `oauth_identities`, and later logins use that subject. OAuth does not
create users or project memberships. Account and project access remain
owner-managed, and a provider can be linked to only one local account.

The sign-in page discovers enabled providers from `GET /v1/auth/providers`.
When no provider is configured, password sign-in remains available and
provider controls are disabled. `GET /v1/auth/oauth/{provider}/authorize`
starts the flow; `/callback` completes it. OAuth failures return to `/login`
with a fixed, non-sensitive error code. Provider login is rate-limited using
the same fail-closed Redis controls as password login and recorded as
`auth.oauth_login`; unverified emails, unknown accounts and identity conflicts
are rejected without creating accounts.

## Backups

Backups use PostgreSQL custom format and always write a SHA-256 sidecar. Run a
backup before upgrades, restores, manual data changes and on a schedule.

Production (Compose `postgres` service, no host PostgreSQL tools required):

```bash
mkdir -p backups
BV_BACKUP_MODE=docker \
COMPOSE_FILE=deploy/compose.production.yml \
COMPOSE_ENV_FILE=deploy/env.production \
./scripts/backup-postgres.sh backups
```

Development stack:

```bash
BV_BACKUP_MODE=docker make backup
```

Local PostgreSQL with `pg_dump`/`pg_restore` installed (`BV_BACKUP_MODE=local`
is the default):

```bash
BV_DATABASE_URL=postgresql://user:pass@host:5432/blackvariant make backup
```

The output is `backups/blackvariant-<UTC timestamp>.dump` plus `.sha256`. Copy
both files off the host. The backup contains database rows and encrypted
provider-secret ciphertext, so keep it private; it does not contain
`BV_ENCRYPTION_KEY`. Store that key separately in your secret manager, otherwise
stored provider secrets cannot be decrypted after a disaster.

## Restore

Restores replace database objects with `pg_restore --clean --if-exists` inside
one transaction. The script refuses non-dumps (checks the `PGDMP` header),
verifies the sidecar checksum when present, requires interactive confirmation
(typing `restore`) and refuses non-interactive runs without `--yes`.

Production procedure:

```bash
COMPOSE="docker compose --env-file deploy/env.production -f deploy/compose.production.yml"

# 1. Take a fresh backup of the current state and copy it off-host.
# 2. Stop writers so no connections interfere with DROP/restore.
$COMPOSE stop web api

# 3. Restore into the running postgres service.
BV_BACKUP_MODE=docker \
COMPOSE_FILE=deploy/compose.production.yml \
COMPOSE_ENV_FILE=deploy/env.production \
./scripts/restore-postgres.sh backups/blackvariant-YYYYMMDDTHHMMSSZ.dump

# 4. Start the stack again (API applies any newer migrations on start).
make prod-up
curl -fsS https://YOUR_DOMAIN/readyz
```

If the whole stack is down, bring up only PostgreSQL first with
`$COMPOSE up -d postgres`, wait for health, then restore. Development:
`BV_BACKUP_MODE=docker make restore FILE=backups/<name>.dump` (defaults to local
PostgreSQL client mode without `BV_BACKUP_MODE=docker`). There is no
point-in-time recovery or WAL archiving in this repository; RPO is the age of
the latest dump and RTO includes the restore time.

## Retention

`bv retention purge` deletes expired rows in bounded batches: traces, runs
(with verdicts/steps/items) and idempotency keys older than each project's
`retention_days` (falling back to `BV_DEFAULT_RETENTION_DAYS`, default 30), plus
old audit events after `BV_AUDIT_RETENTION_DAYS` (default 365) and expired or
revoked sessions in global runs. Scenarios, memberships, projects and provider
secrets are kept. Each scoped or global run records `retention.purged` audit
events with counts only.

The API can run the same global purge on a schedule in-process. Set
`BV_RETENTION_INTERVAL_SECONDS` to a positive value (production templates use
`21600`, Render uses `86400`): the process runs one purge at startup and then
repeats every interval, logging counts only and never failing startup if the
database is briefly unavailable. Leave it at the default `0` to disable the
scheduler. This is a single-process loop suited to the single API container in
the provided Compose topology; multi-replica deployments should disable it and
use an external scheduler instead.

You can still run the command manually (or from host cron when the scheduler is
disabled; owner credentials are not needed because the CLI talks to PostgreSQL
directly):

```bash
# Example crontab entry - 03:15 every day, inside the API container
15 3 * * * cd /srv/blackvariant && docker compose --env-file deploy/env.production -f deploy/compose.production.yml exec -T api bv retention purge >> /var/log/blackvariant-retention.log 2>&1
```

Use `--project PROJECT_UUID` to purge one project. The command prints a JSON
report with `projects_scanned`, `traces_deleted`, `runs_deleted`,
`idempotency_keys_deleted`, `audit_events_deleted` and `sessions_deleted`.

## Spend controls, kill switch and provider secrets

Owners manage these per project from the console Settings screen (or the
owner-only API):

- `kill_switch` - rejects new run uploads with 403 `run-policy-violation`
  (`kill_switch`) while leaving existing runs readable. Turn it off to resume.
  The switch is checked under a project row lock with idempotency handling, so
  a retried upload cannot bypass it.
- `max_cost_per_run_usd` - rejects a run upload whose reported replay cost
  exceeds the limit with 402; `monthly_budget_usd` rejects a run that would push
  month-to-date spend over budget. Spend is the sum of stored run-item costs,
  not a provider invoice.
- `max_concurrent_runs` - optional per-project Redis lease cap; exceeded uploads
  get 429 `run-concurrency-limit` with `Retry-After`. When unset, the global
  `BV_MAX_CONCURRENT_RUNS` applies.
- `retention_days` - per-project retention used by the purge command.
- Provider secrets (`anthropic`, `openai`) are stored AES-256-GCM encrypted with
  `BV_ENCRYPTION_KEY` and project/provider AAD. The API never returns nonce,
  ciphertext or plaintext; if `BV_ENCRYPTION_KEY` is unset the endpoint answers
  503 `encryption-not-configured`. Changing the key makes existing ciphertexts
  unreadable; rotate by updating the key and re-entering each provider secret.
  There is no automatic re-encryption CLI.

## Audit log

Security-relevant actions are recorded as `audit_events`: global auth events
(`auth.login`, `auth.logout`, `auth.oauth_login` with project id null) and project events
(`trace.uploaded`, `scenario.created`, `scenario.version_added`,
`run.uploaded`, `api_key.revoked`, `project.settings_updated`,
`project.member_added`, `project.member_role_changed`,
`project.member_removed`, `provider_secret.configured`,
`provider_secret.deleted`, `retention.purged`). API key creation happens only in
the CLI and is not an API audit event. Events carry actor, action, target ids
and small JSON metadata; they never contain passwords, secrets, raw traces or
run payloads. Owners read the project log from Settings or
`GET /v1/project/audit` with cursor pagination and an optional action filter.

## Security operations notes

- Never publish the API, PostgreSQL or Redis ports in production. The
  production Compose file publishes only Caddy. `BV_TRUST_PROXY_HEADERS=true` is
  safe because Caddy overwrites `X-Real-IP`; it is not safe if clients can reach
  the API directly.
- Development Compose publishes API port 8000 and sets
  `BV_TRUST_PROXY_HEADERS=true` for browser work through Caddy. Treat that port
  as local-only and do not expose it on a network.
- Sessions are HttpOnly, `SameSite=Lax`, `Path=/` cookies, `Secure` by default
  in production, with a per-session CSRF token required on unsafe methods for
  cookie-authenticated requests. `BV_SESSION_TTL_HOURS` bounds session lifetime.
  Password reset revokes all sessions; API keys remain active until revoked.
- CORS is denied unless `BV_CORS_ORIGINS` lists exact `http(s)` origins (no
  wildcards or paths). Same-origin console deployments need no CORS entry. The
  console uses same-origin `/v1` through Caddy or the Vite proxy.
- Security headers: the API sends baseline headers, a deny-all CSP for API
  responses and `Cache-Control: no-store` for `/v1/*`; Caddy adds HSTS and a
  restrictive console CSP only on SPA responses. In single-container mode
  (`BV_WEB_DIR`, used by the Render image) the API serves the built console and
  sends the same console CSP on non-API routes while keeping the API CSP on
  `/v1`, `/healthz`, `/readyz` and problem+json errors. API docs routes use a
  relaxed Swagger CSP. The theme pre-paint script is the external same-origin
  `/theme-boot.js`, so the console CSP needs no inline script.
- Structured logs go to stdout (`BV_LOG_LEVEL`); they contain request ids,
  paths, status and durations, never raw trace/scenario/run payloads or
  credentials. Inspect with `make prod-logs`.
- There is no user-disable endpoint. Removing project memberships removes
  access to that project; password reset revokes browser sessions. API keys
  are revocable per key.

## Not automated in this repository

- Self-hosted deployment provisioning (DNS, server firewall, TLS certificate
  issuance) is operator work; `deploy/compose.production.yml` produces the
deployable stack but nothing is live until you run it on a host. The Render
  Blueprint in `render.yaml` provisions the hosted instance at
  https://blackvariant.onrender.com on Render's free plans.
- No backup scheduler, offsite replication, WAL archive or tested disaster
  recovery drill; add host cron/systemd timers around the backup script and copy
  dumps off-host.
- Retention purge has an optional single-process in-process scheduler
  (`BV_RETENTION_INTERVAL_SECONDS`), not a separate worker queue. Multi-replica
  deployments should disable it and schedule `bv retention purge` externally.
- No zero-downtime deploys, multiple API replicas or HA PostgreSQL in the
  provided Compose file; migrations run on API container start.
- No automatic encryption-key rotation/re-encryption.
- No S3/MinIO payload offload: trace, scenario and run payloads are stored in
  PostgreSQL (bounded by validation limits). The development Compose MinIO
  service is not wired into the API path.
- Server-side provider execution and LLM judges are not implemented. Client-side
  `blackvariant.providers` adapters (`MockProviderAdapter`, `OpenAIAdapter`,
  `AnthropicAdapter`) exist for recording agent model calls in the user's
  process; provider secrets are stored ready for future server-side use, replay
  remains local against recorded calls and fake tools, and the server makes no
  LLM calls.
