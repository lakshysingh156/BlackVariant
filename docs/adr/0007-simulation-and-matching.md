# ADR 0007: Simulated tools, matching and local replay contract

- Status: accepted
- Date: 2026-12-23

## Context

Replaying a scenario must let an agent call tools while guaranteeing that no
real system is touched. Tools need deterministic results: either from a
stateful fake world or from recorded calls from a trace. Unmatched calls need
an explicit, safe policy. Replay executes the user's agent locally; the server
never runs it (ADR 0002).

## Decision

- Resolution order in `src/blackvariant/sim/simulator.py`: (1) a stateful fake
  registered for the tool name; (2) the first unconsumed recorded call with the
  same name whose arguments match under the configured strategy; (3) the
  unmatched-call policy (`fail`, `flag`, or `fallback`). Matching is first-match,
  and a matched recorded call is consumed once; recorded results are deep-copied
  to the agent.
- Matching lives in `src/blackvariant/sim/matching.py` and returns a
  `MatchOutcome(matched, index, strategy, reason)`. `strict` is raw JSON
  equality (int/float and bool/number distinct); `exact` ignores mapping key
  order, collapses string whitespace, and compares numbers numerically; `fuzzy`
  allows recorded mappings to contain extra keys and case-folds strings. Lists
  always require equal length and order. Implemented after the user explicitly
  authorized writing the matching logic for Milestone 2.
- Safety guard: the simulator owns no real tool implementations. The handler
  map given to the agent resolves any non-empty tool name to the simulator.
  Under `fallback`, a `write` tool (or any tool without a classification, which
  defaults to `write`) raises `RealSideEffectError` and marks the run fatal. A
  `fail` unmatched call raises `UnmatchedToolCallError` and is recorded as a
  fatal error, so a run fails even if the agent catches the exception. `flag`
  records `{tool, arguments, reason, policy}` in `flags` and returns a synthetic
  `{"error": ...}` result to the agent.
- `StatefulFake` (`sim/fakes.py`) receives a deep copy of the scenario's
  `initial_state` into `self.state` and returns `tools()` mapping names to
  handlers. The replay runner builds a fresh fake per run, so runs do not leak
  state into each other or into the scenario.
- `blackvariant.replay.run_scenario` is local-only: it records steps through
  the existing `Recorder` (`agent_name="replay"`, redaction off because steps
  stay in-process and are not uploaded), loops over `user_turns`, calls
  `agent(messages, tools=handlers)`, requires a string answer, evaluates YAML
  checks, and returns `ReplayResult`. Steps are deep-copied; the final world
  state is the fake's state or a copy of `initial_state`. Entry points are
  loaded by `load_callable("package.module:function")` and errors are reported
  as `ReplayConfigError`.
- `bv replay` wires file parsing, entry point loading, replay and check
  evaluation in the local process. Exit codes: 0 pass, 1 failed check or runtime
  error, 2 invalid input/config. It never reads `BV_DATABASE_URL`.

## Consequences

- The same runner and simulator will be reused by repeats and verdicts in M3
  without changing scenario semantics.
- Python predicate checks and the replay agent run with the user's local
  privileges; that is the user's own code and the design boundary (server never
  executes it). The API stores predicate strings without resolving them.
- `fallback` is deliberately conservative: it can never invoke a real tool, so
  it is a flag-and-synthetic-error policy for read tools and a hard failure for
  write tools.
- LLM provider adapters, response caching and baseline-vs-candidate runs are not
  part of M2 and remain TODO for later milestones.
