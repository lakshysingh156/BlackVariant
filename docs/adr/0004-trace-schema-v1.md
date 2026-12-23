# ADR 0004: Trace schema v1

- Status: accepted
- Date: 2026-12-23

## Context

A trace is the recorded run a scenario is later replayed and compared against.
It crosses a trust boundary: the agent process is user-controlled and so is
every string in the payload. The schema also has to be stable enough to store
in JSONB and evolve later (the spec requires a `schema_version` field).

## Decision

- Trace documents are defined once in `src/blackvariant/schemas/trace.py`
  (Pydantic v2, strict, `extra="forbid"`) and reused by the SDK, the API and
  the database repository. There is no second hand-written copy of the shape.
- Steps are discriminated by `type`: `model_call` and `tool_call`. Indices are
  sequential from zero. Messages follow OpenAI-style roles with validators for
  `tool_calls` / `tool_call_id` invariants.
- `schema_version` is the integer `1` in v1. `parse_trace` rejects anything
  else via schema validation.
- Limits enforced before or during validation: 256 KiB raw body (`too_large`),
  JSON nesting depth 32 (`too_deep`, checked iteratively, no recursion),
  at most 200 steps, 200 messages, 65,536 characters per string, 50 metadata
  keys and 20 tags. No `eval`, `exec` or `pickle` anywhere.
- The SDK redacts secrets at finalize time (`redact_value` with key-name rules
  plus credential regexes), truncates over-long strings with
  `... [truncated]` and drops `None` fields so the stored payload equals the
  SDK payload byte-for-byte in structure.
- **Deviation, tracked as TODO:** the spec says objects over 256 KiB go to
  S3-compatible storage (MinIO locally). v1 instead rejects traces over
  256 KiB with HTTP 413 (`urn:blackvariant:problem:trace-too-large`) and keeps
  everything inline in Postgres JSONB. An S3 client adds a dependency that
  needs approval, and no feature reads traces over the cap yet. This must be
  revisited before M6 or when the spec is re-read.

## Consequences

- One source of truth for the wire format; adding a field is a schema change
  plus a migration if it becomes a column.
- Oversize traces are skipped by the SDK by default (`on_oversize="skip"`) and
  can raise `TraceTooLargeError` when `on_oversize="error"`.
- The API can validate an upload before touching the database, and the
  integration tests cover depth, oversize, malformed JSON and smuggled fields
  (`project_id` in the body is rejected by `extra="forbid"`).
