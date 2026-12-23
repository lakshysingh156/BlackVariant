# ADR 0008: Repeats and statistical verdicts

- Status: accepted
- Date: 2026-12-23

## Context

Agent behaviour is stochastic: the same scenario can pass on one run and fail
on the next. A single pass/fail comparison between baseline and candidate would
either block releases on baseline noise or hide regressions behind a lucky
candidate run. The spec asks for N repeats (default 5), a statistical verdict
(`pass` / `regression` / `flaky` / `improved`), a flakiness score derived from
baseline variance, flaky quarantine, and server-side recomputation so a client
cannot dictate the verdict.

## Decision

- **Repeats are independent.** `compare/repeats.py::run_repeats` calls
  `run_scenario` N times for one variant. Each repeat builds a fresh fake world
  from `initial_state`, opens a new recorder and starts from a clean
  conversation. Agent and fakes callables are reused, so they must be
  stateless across calls (documented in the module and CLI help). Latency is
  wall time per repeat; `cost_usd` is the sum of optional `usage.cost_usd`
  values on model-call steps, or `None` when no step reports cost.
- **Verdict rule** (`compare/verdict.py::decide_from_counts`):
  - Flakiness score is baseline Bernoulli variance scaled to `[0, 1]`:
    `round(4 * p_b * (1 - p_b), 4)`. It is `0` when every baseline repeat
    agrees and `1` at a 50/50 baseline.
  - A **stable baseline** (`p_b` is 0 or 1) is treated as a deterministic
    contract with `noise_margin = 0`: a lower candidate pass rate is
    `regression`, a higher one is `improved`, an equal one is `pass`.
  - A **mixed baseline** is flaky. The noise margin is the approximate 95%
    two-proportion sampling margin
    `z * sqrt(p_b(1-p_b)/n_b + p_c(1-p_c)/n_c)` with `z = 1.96`
    (configurable parameter, default `DEFAULT_Z`). A candidate delta below
    `-margin` is `regression`, above `+margin` is `improved`; anything inside
    the margin is `flaky` and **quarantined**.
  - Only `regression` blocks a release (`blocks_release`). Flaky scenarios are
    reported and quarantined instead of failing the change.
  - Every result carries counts, pass rates, flakiness score, noise margin and
    a human-readable `reason`; validation rejects empty samples, counts outside
    `[0, total]` and non-positive `z`.
- **Run aggregation** (`aggregate_verdict`): severity order is
  `regression > flaky > improved > pass`. A run with no scenarios is rejected.
- **Server recomputation.** The upload schema requires per-repeat `passed`
  values to satisfy `status == "ok" and all(checks passed)`, and the API
  recomputes each scenario verdict from the baseline/candidate pass counts with
  the same `decide_from_counts` function before storing it. Client-supplied
  verdicts do not exist in the wire schema; the browser displays stored
  verdicts, it never computes them.
- **Uniform repeats per run.** Each scenario must have equal baseline and
  candidate repeat counts, and every scenario in one run must use the same
  repeat count (1-20, default 5). This keeps the run-level `repeats` column
  unambiguous and the UI consistent.

## Consequences

- A stable baseline means any single candidate failure is a regression; teams
  that expect noise should raise repeats so the baseline captures it.
- The normal approximation is intentionally simple and auditable; the z value
  is a parameter so a later milestone can tune it without changing the data
  model. It is not a claim of exact frequentist testing for very small N.
- The verdict is a pure, I/O-free function covered by unit and property-based
  tests; CLI (`bv compare`) and server use the identical implementation.
- Response caching, model pinning and provider calls do not exist yet; repeats
  re-run the local agent against fake tools deterministically until real
  provider adapters land.
