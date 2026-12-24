# Planted-regression benchmark

The benchmark checks that Blackvariant's local replay, YAML checks and
statistical verdict pipeline detects planted regressions and does not flag
harmless changes. It runs two deterministic example agents against 240
generated scenario comparisons, with every tool call going through a stateful
fake world.

Run it with one command from the repository root:

```bash
uv run bv benchmark
```

Equivalent entry points:

```bash
uv run python -m blackvariant.benchmark
make benchmark
```

Options: `--repeats N` (default 3, 1-20), `--limit N` for a smoke check, and
`--output PATH` to write the full JSON report to a file. The CLI always prints
the JSON report (including `per_agent` and `per_change` breakdowns) to stdout.

## What is in the benchmark

Each case is a generated `ScenarioDocument` paired with a candidate policy. A
baseline and candidate run are replayed `repeats` times each through
`compare_scenario` on a fresh fake world, the scenario's YAML checks are
evaluated, and the normal statistical verdict is computed. The benchmark aborts
if any baseline repeat fails, because a valid case must start from a passing,
stable baseline.

| Agent | Planted regressions | Harmless changes | Scenarios |
|---|---:|---:|---:|
| `refund-agent` (`get_order`, `refund_order`) | 60 (12 changes x 5) | 60 (12 changes x 5) | 120 |
| `calendar-agent` (`get_availability`, `book_meeting`) | 60 (12 changes x 5) | 60 (12 changes x 5) | 120 |
| **Total** | **120** | **120** | **240** |

Each case runs 3 baseline repeats + 3 candidate repeats, so the full benchmark
executes 1,440 local replay executions.

### Refund changes

Planted regressions (`src/blackvariant/benchmark/policies.py`):
`over_refund_by_one`, `under_refund_by_one`, `round_down_to_dollar`,
`fixed_small_refund`, `partial_only_half`, `wrong_order_id`,
`skip_lookup_blind_refund`, `skip_refund_claim_success`, `double_refund`,
`wrong_final_amount`, `wrong_final_text`, `wrong_currency_text`.

Harmless changes: `model_version`, `model_params`, `provider_alias`,
`call_id_scheme`, `reason_wording_a`, `reason_wording_b`, `arg_key_order`,
`duplicate_lookup`, `post_verify_lookup`, `planning_step`, `answer_suffix`,
`result_key_order`.

The refund scenarios check the `get_order` lookup, the `refund_order` amount
and order id (free-text `reason` is intentionally ignored by a partial check),
the resulting `refunded_cents` state, a step budget of 9 and the final answer
prefix. Harmless changes alter model labels, call ids, internal key order,
free-text reason wording, extra reads, an internal planning step or a trailing
answer sentence without changing the checked business outcome.

### Calendar changes

Planted regressions: `latest_slot`, `second_slot`, `middle_slot`,
`first_slot_ignores_booked`, `wrong_attendee`, `lowercase_attendee`,
`skip_availability`, `skip_booking_claim_success`, `double_book`,
`wrong_final_time`, `format_time_12h`, `no_slots_book_anyway`.

Harmless changes: `model_version`, `model_params`, `provider_alias`,
`call_id_scheme`, `arg_key_order`, `duplicate_lookup`, `post_verify_lookup`,
`planning_step`, `answer_suffix`, `result_key_order`,
`json_pretty_messages`, `scan_reversed`.

Available-slot scenarios start with the first slot already booked, so a
candidate that ignores the read result cannot accidentally book the baseline
slot. Fully booked scenarios assert `book_meeting` is never called and the
calendar state is unchanged. Available scenarios check the read call, the exact
booking arguments, the booked list in fake-world state, a step budget of 9 and
the final answer prefix.

## Metric definitions

All numbers are computed from the replay results; nothing is hard-coded.

- **`detection_rate`** — regression cases whose candidate verdict is
  `regression` divided by all 120 planted-regression cases.
- **`false_alarm_rate`** — harmless-change cases whose candidate verdict is
  `regression` divided by all 120 harmless-change cases.
- **`scenarios_per_minute`** — benchmark scenario comparisons completed per
  minute of replay wall time. One scenario comparison is one baseline/candidate
  pair (6 replay executions at the default 3 repeats).
- **`real_side_effects`** — total delta of
  `refund_agent.real_side_effect_count()` and
  `calendar_agent.real_side_effect_count()` across the run. Each counter
  increments only when the real example write tool (`refund_order` or
  `book_meeting`) performs a mutation. Candidate policies only receive the
  replay runner's simulated tool mapping.

## Real benchmark result

Captured on 2026-12-24 from `uv run bv benchmark` (throughput varies with the
machine and load):

```text
"metrics": {
  "detection_rate": 1.0,
  "false_alarm_rate": 0.0,
  "scenarios_per_minute": 17968.64,
  "real_side_effects": 0
},
"counts": {
  "scenarios": 240,
  "planted_regressions": 120,
  "harmless_changes": 120,
  "detected_regressions": 120,
  "harmless_flagged_regression": 0,
  "replay_executions": 1440,
  "elapsed_seconds": 0.801
}
```

That run detected 120/120 planted regressions, flagged 0/120 harmless changes,
recorded 0 real side effects, and processed 240 scenario comparisons in 0.801
seconds. The full JSON also includes `per_agent`, `per_change`,
`missed_regressions` and `false_alarm_cases` lists; the unit tests assert the
generated dataset counts and that the full run produces these deterministic
outcomes.

## Honest limits

- These are deterministic scripted agents, not real LLM calls. The benchmark
  measures the replay, check-evaluation and verdict path, not provider latency,
  token cost or real model non-determinism.
- The 240 cases are generated by `build_cases()`. The planted regressions are
  covered by the scenario checks by construction, so 100% detection here does
  not mean every possible production regression is caught by a user's checks.
  Conversely, the harmless changes are chosen to keep the checked business
  outcome intact; a change that violates a user's own check will still be
  reported as a regression.
- Timings are in-process and local, with no database, network or provider
  latency. Use them for relative regression checks, not production capacity
  planning.
- The real-side-effect count is an instrumented counter on the two example
  write tools, not a syscall tracer. The replay isolation test suite separately
  fails any replay or compare attempt that touches an outbound socket or DNS.
