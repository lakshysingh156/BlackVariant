# ADR 0002: The server never executes agent code

- Status: accepted
- Date: 2026-12-22

## Context

BlackVariant replays recorded runs against a changed prompt, model or tool. A
naive design would upload agent code and re-run it on the server. That turns
every trace and scenario into a remote code execution vector and makes the
service responsible for arbitrary user code.

## Decision

The server never executes user agent code. Agent code runs only in the user's
process (their laptop or CI). The server handles traces, scenarios, replay
orchestration against the provider interface with fake tools, verdicts and
reports. "Managed replay" where the server runs agents is out of scope.

Every tool call that the simulator classifies as write-class must resolve to a
fake implementation; if it does not, the run raises `RealSideEffectError` and
fails instead of touching a real system.

## Consequences

- The server-side attack surface is data parsing and provider calls, not code
  execution.
- Replay runs against the provider interface with simulated tools; the local
  replay runner (Milestone 2) is the primary execution path.
- Traces and scenarios stay untrusted input: validated, size-limited and never
  evaluated.
