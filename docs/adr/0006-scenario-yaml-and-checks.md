# ADR 0006: Scenario YAML, checks and immutable versions

- Status: accepted
- Date: 2026-12-23

## Context

A scenario describes a replayable agent task: scripted user turns, fake-world
state, tool classification, recorded tool calls, simulation settings and success
checks. The same document is edited as YAML in a repository and stored by the
API. Scenario data is untrusted: it crosses the same boundary as traces and
must never cause code execution on the server.

## Decision

- One strict schema in `src/blackvariant/schemas/scenario.py`
  (`extra="forbid"`) is the single definition used by CLI, API and storage. It
  is data only: `scenario_version: 1`, name/description/tags, `user_turns`,
  `initial_state`, `tools` (`read`/`write`), `simulation` (`strict|exact|fuzzy`,
  `fail|flag|fallback`), `recorded_calls` and discriminated `checks`
  (`tool_called`, `tool_not_called`, `state_equals`, `max_steps`,
  `answer_matches`, `python`).
- YAML is parsed in `scenarios/yaml_io.py` with a `yaml.SafeLoader` subclass:
  anchors and aliases are rejected, node count is capped at 20,000, the byte cap
  is 128 KiB, nesting depth is 32, and the YAML 1.1 boolean/timestamp implicit
  resolvers are replaced with core-schema rules (`true`/`false` only). The
  stored version is canonical YAML produced from the validated document, not the
  raw upload.
- **PyYAML dependency:** `pyyaml` (runtime) and `types-pyyaml` (dev) were added
  for YAML parsing. This is the only dependency beyond the spec's fixed stack in
  Milestone 2 and is flagged for approval; the safe loader subclass is required
  because `yaml.safe_load` alone still resolves aliases and YAML 1.1 scalars.
- Checks are declarative. `tool_called` uses the same JSON equality/containment
  helpers as the simulator; `state_equals` resolves dotted paths through
  mappings and list indexes; `answer_matches` uses `re.search` with the pattern
  compiled at validation time (max 500 chars); `max_steps` counts all replay
  steps; `python` predicates are validated as `package.module:function` strings
  and executed only by the local replay runner.
- `POST /v1/scenarios/from-trace` builds a draft from a trace: user turns from
  the latest model call's user messages, recorded calls from tool steps,
  observed tools classified as `write` by default, optional caller overrides for
  name, description, tags, initial state, tools and checks.
- Storage is `scenarios` (mutable summary + `latest_version`) plus
  `scenario_versions` (insert-only: version, schema_version, canonical `yaml`,
  JSONB `payload`, optional `source_trace_id` `ON DELETE SET NULL`). Versions
  are immutable: there is no update or delete endpoint; a new upload adds
  version N+1 and advances `latest_version`. Unique `(scenario_id, version)`,
  checks on version/schema_version/name/yaml length, FK to project and
  scenario, migration `0002_scenarios` (reversible and covered by migration
  tests). A failed validation never creates a version or moves
  `latest_version`.

## Consequences

- The server validates and stores scenarios without importing user code,
  keeping ADR 0002 intact.
- YAML edits preserve comments only in the user's file; stored versions use
  canonical YAML so diffs in the product are deterministic.
- Rejected requests map to typed RFC 7807 problems: 413 `scenario-too-large`,
  400 `scenario-invalid-yaml`, 422 `scenario-too-deep` / `scenario-validation`
  (with per-field errors) / `scenario-build-failed`, 404
  `scenario-not-found` / `scenario-version-not-found`.
- LLM judge checks and LLM-simulated users from the wider spec are not
  implemented in M2 (tracked as later/v1.5 work); no LLM provider adapters are
  wired yet.
