# ADR 0012: Planted-regression benchmark

- Status: accepted
- Date: 2026-12-24

## Context

The product promise needs evidence that replay, checks and verdicts catch
behaviour changes and do not flag harmless edits. The repository had one
deterministic refund example agent and no benchmark or metrics script. We need
a reproducible one-command benchmark with 100+ planted regressions and 100+
harmless changes across two example agents, reporting detection rate,
false-alarm rate, scenarios per minute and real-side-effect count, without
inventing or hard-coding numbers.

## Decision

- **Second example agent.** `examples/calendar_agent.py` is a deterministic
  scripted scheduling agent with `get_availability` (read) and `book_meeting`
  (write), a scripted calendar model, and `examples/calendar_fakes.py` with a
  `StatefulFake` world plus two runnable YAML scenarios (available slot and no
  slots). Both example agents expose `real_side_effect_count()` counters that
  increment only on real write-tool mutations.
- **Generated benchmark cases.** `benchmark/scenarios.py` deterministically
  builds 120 planted-regression cases and 120 harmless-change cases: 60 + 60
  per agent, with 12 distinct changes per kind per agent and 5 scenario
  variations each. Refund and calendar scenarios use unique ids/days, realistic
  initial fake-world state, and YAML checks (`tool_called`, `tool_not_called`,
  `state_equals`, `max_steps`, `answer_matches`).
- **Candidate policies are real replay agents.** `benchmark/policies.py`
  implements a refund policy and a calendar policy with one `fault` or one
  `harmless` switch. They speak the same OpenAI-style message contract and SDK
  recorder as the example agents, and call only the `tools` mapping supplied by
  the replay runner. Harmless changes cover labels/model params, call ids,
  argument/result key order, free-text wording, extra reads, a planning step,
  answer suffix, message JSON formatting and an internal scan order.
- **Benchmark runs the real compare pipeline.** `benchmark/runner.py` calls
  `compare_scenario` for every case with the example fake worlds and 3 repeats
  per side by default, evaluates checks and uses the normal statistical verdict.
  It raises `BenchmarkError` if any baseline repeat fails, and does not assert
  or force candidate outcomes; metrics are computed from the actual verdicts.
- **One-command interface and output.** `bv benchmark` (also
  `python -m blackvariant.benchmark` and `make benchmark`) prints a JSON report
  with `metrics` (`detection_rate`, `false_alarm_rate`, `scenarios_per_minute`,
  `real_side_effects`), `counts`, `definitions`, `per_agent`, `per_change`,
  `missed_regressions` and `false_alarm_cases`, and optionally writes it with
  `--output`. `scenarios_per_minute` is defined as scenario comparisons per
  minute of replay wall time; `real_side_effects` is the delta of the two
  example agents' real write-tool counters. No new dependency, table, migration
  or server endpoint was added.

## Consequences

- `uv run bv benchmark` runs all 240 generated comparisons in about one second
  on the development machine and gives a deterministic detection rate and
  false-alarm rate for the checked behaviours; throughput is machine-dependent
  and the report itself does not include wall-clock expectations.
- The benchmark is synthetic and local: it measures the replay/check/verdict
  pipeline for deterministic scripted agents, not real model calls or provider
  latency. The 100% detection result means the generated checks cover the
  planted faults; it does not claim arbitrary production regressions are caught.
- Harmless-change false alarms are measured against scenarios whose checks were
  written around business outcomes (partial arguments, answer prefixes, state
  and step budget), so wording, ordering and capture-only differences pass.
- If the example agents, fake worlds, verdict rules or check evaluation change,
  the benchmark tests and report expose the effect. A baseline failure aborts
  the run instead of producing a misleading metric.
