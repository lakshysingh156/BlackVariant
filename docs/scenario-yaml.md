# Scenario YAML and local replay

A scenario is a data-only description of one agent task: scripted user turns,
an initial fake-world state, tool classifications, recorded tool calls,
simulation settings and success checks. Scenarios are validated and stored by
the API under `/v1/scenarios`; replay runs entirely in the local process via
`bv replay` and `blackvariant.replay.run_scenario`. The server never executes a
scenario or any agent code (ADR 0002, ADR 0006).

## File and parsing limits

| Limit | Value |
|---|---|
| Max YAML bytes | 128 KiB (`128 * 1024`) |
| Max YAML nodes | 20,000 |
| Max JSON depth | 32 |
| Max user turns | 20, each 8,000 chars, non-whitespace |
| Max recorded calls | 200 |
| Max checks | 100 |
| Max tools | 100, names 1-128 chars |
| Max tags | 20, unique, each 1-40 chars |
| Max state path length | 200 chars |
| Max regex length | 500 chars |
| Max predicate length | 200 chars |

YAML is parsed with a `yaml.SafeLoader` subclass that rejects anchors and
aliases, counts nodes, and uses core-schema booleans (`true` / `false` only;
`yes`, `on`, etc. stay strings). Timestamps stay strings. The document must be a
mapping and is validated by strict Pydantic models (`extra="forbid"`).

## Example

[`src/blackvariant/examples/refund_scenario.yaml`](../src/blackvariant/examples/refund_scenario.yaml):

```yaml
name: Refund ORD-1001
description: Customer asks for a full refund on a delivered order.
tags: [refund, example]
user_turns:
  - Please refund order ORD-1001
initial_state:
  orders:
    ORD-1001:
      order_id: ORD-1001
      customer: maya@example.test
      item: Mechanical keyboard
      amount_cents: 4999
      currency: USD
      status: delivered
      refunded_cents: 0
tools:
  get_order: read
  refund_order: write
simulation:
  strategy: exact
  unmatched: fail
recorded_calls:
  - name: get_order
    arguments: {order_id: ORD-1001}
    result:
      order_id: ORD-1001
      customer: maya@example.test
      item: Mechanical keyboard
      amount_cents: 4999
      currency: USD
      status: delivered
      refunded_cents: 0
      refundable_cents: 4999
  - name: refund_order
    arguments: {order_id: ORD-1001, amount_cents: 4999, reason: customer request}
    result:
      order_id: ORD-1001
      refunded_cents: 4999
      total_refunded_cents: 4999
      reason: customer request
      status: refunded
checks:
  - type: tool_called
    name: get_order
    args: {order_id: ORD-1001}
    mode: exact
  - type: tool_called
    name: refund_order
    args: {order_id: ORD-1001, amount_cents: 4999, reason: customer request}
    mode: exact
  - type: state_equals
    path: orders.ORD-1001.refunded_cents
    value: 4999
  - type: max_steps
    value: 5
  - type: answer_matches
    pattern: '^Refunded \$49\.99 \(USD\) for order ORD-1001\.$'
```

## Top-level fields

| Field | Type | Default | Notes |
|---|---|---|---|
| `scenario_version` | `1` | `1` | Only version 1 is accepted |
| `name` | string | required | 1-200 chars; also the scenario name stored by the API |
| `description` | string or null | `null` | Max 2,000 chars |
| `tags` | list of strings | `[]` | Up to 20 unique tags |
| `user_turns` | list of strings | required | At least one turn |
| `initial_state` | mapping | `{}` | JSON state handed to a fake world (deep copy per run) |
| `tools` | mapping name -> `read` / `write` | `{}` | Anything unclassified is treated as `write` at simulation time |
| `simulation` | `{"strategy", "unmatched"}` | `exact`, `fail` | See below |
| `recorded_calls` | list | `[]` | Ordered recorded tool results |
| `checks` | list | `[]` | Evaluated after the agent finishes |

### Recorded calls

```yaml
recorded_calls:
  - name: get_order             # required, 1-128 chars
    arguments: {order_id: ORD-1001}
    status: ok                  # ok (default) or error
    result: {order_id: ORD-1001} # any JSON value, default null
    # error: "backend timeout"  # required iff status is error, forbidden otherwise
```

An `error` recorded call must have a non-empty `error` and must not include a
`result`. Replaying it raises `SimulatedToolError` inside the agent. `arguments`,
`result` and `values` in checks are arbitrary JSON values up to depth 32.

### Simulation settings

`simulation.strategy` controls how invoked tool arguments are compared to the
arguments of recorded calls:

| Strategy | Rules |
|---|---|
| `strict` | Raw JSON equality. `1` and `1.0` differ, `true` and `1` differ, whitespace is significant. |
| `exact` (default) | Same keys at every mapping level, same list length and order; strings compared after trimming and collapsing whitespace runs (case-sensitive); int/float compare numerically; mapping key order ignored. |
| `fuzzy` | Every key in the invoked arguments must exist in the recorded arguments (extra recorded keys allowed at every mapping level); strings are whitespace-collapsed and case-folded; numbers compare numerically; lists still need equal length and order. |

The first matching recorded call wins and is consumed once; later identical
calls need another recorded entry.

`simulation.unmatched` applies when a tool has no stateful fake and no matching
recorded call remains:

| Policy | Behaviour |
|---|---|
| `fail` (default) | Records a fatal error (`UnmatchedToolCallError`) and raises it to the agent. The run fails even if the agent catches the exception. |
| `flag` | Appends a flag entry and returns `{"error": "Unmatched simulated call: ..."}` to the agent; the run itself can still pass its checks. |
| `fallback` | For a `read` tool: flags the call and returns the synthetic error result (same as `flag`). For a `write` tool or an unclassified tool: raises `RealSideEffectError` and fails the run. |

**Safety invariant:** the simulator has no real tool implementations. Every
write-classified (and unclassified) tool must resolve to a stateful fake or a
recorded call; otherwise the run raises `RealSideEffectError` and fails.

## Success checks

Checks run in order on the replay result: steps, final answer, final world
state and run error. A replay passes only when its status is `ok` and every
check passes.

| `type` | Fields | Semantics |
|---|---|---|
| `tool_called` | `name`, optional `args`, `mode` (`partial` default or `exact`) | The tool was called at least once. With `args`, `partial` requires the recorded call arguments to contain every key/value in `args` recursively (`json_contains`); `exact` requires full JSON equality (`json_equal`). Without `args`, any call to the tool passes. |
| `tool_not_called` | `name` | No tool step with that name exists. |
| `state_equals` | `path`, `value` | Resolve `path` (dot-separated mapping keys or non-negative list indexes) in the final world state and compare with JSON equality (`true` never equals `1`; int/float compare numerically). Missing paths fail. |
| `max_steps` | `value` (0-1000) | The total number of replay steps (model calls + tool calls) is at most `value`. |
| `answer_matches` | `pattern` | `re.search(pattern, final_answer)` matches. Patterns are validated when the scenario is parsed (`re.compile`), max 500 chars. No final answer fails. |
| `python` | `predicate` (`package.module:function`) | Local-only custom predicate. The server only validates the string format; it never imports, resolves or executes it. |

### Custom Python predicates

`bv replay` (and `run_scenario`) imports `package.module:function` in the local
process. The callable receives a `CheckContext` with:

- `steps`: recorded replay steps (the same JSON-ready dicts shown in output)
- `final_answer`: the last string returned by the agent, or `None`
- `world_state`: final fake state, or a copy of `initial_state` without fakes
- `run_error`: error string if the run failed, else `None`

It returns `bool` or `(bool, detail_string)`. Import failures and exceptions
become a failed check with a detail message; they never crash the run.

## Building a scenario from a trace

`POST /v1/scenarios/from-trace` (and `blackvariant.scenarios.scenario_from_trace`)
creates a scenario draft from a recorded trace (ADR 0006):

- `user_turns` comes from the user messages of the latest `model_call` step in
  the trace (must have at least one; max 20 turns / 8,000 chars each).
- `recorded_calls` comes from every `tool_call` step in order (`ok` and `error`
  statuses preserved).
- `tools` contains every observed tool classified as `write` (the conservative
  default); pass overrides to mark read-only tools as `read`.
- `initial_state` and `checks` are supplied by the caller (`{}` and `[]` by
  default). Tracks the source trace via `source_trace_id` (`ON DELETE SET NULL`).

## Replay agent and fakes contracts

The replay entry point is a callable `'package.module:function'`:

```python
def agent(messages: list[Message], *, tools: Mapping[str, Callable[..., Any]]) -> str: ...
```

- `messages` is the conversation so far, starting with the first scripted user
  turn and extended with each previous answer plus the next user turn.
- `tools` is a mapping that resolves any non-empty tool name to a simulated
  keyword-only handler. Calling a handler records a `tool_call` step.
- The return value must be a `str`; another type fails the run.
- The agent may use `blackvariant.sdk.model_call` to record model steps; other
  steps come from simulated tool calls.

A fakes factory has the signature
`fakes_factory(initial_state: Mapping[str, Any]) -> StatefulFake`. It receives a
deep copy of `scenario.initial_state` and must return a
`blackvariant.sim.fakes.StatefulFake`:

```python
class MyWorld(StatefulFake):
    def tools(self) -> Mapping[str, Callable[..., Any]]:
        return {"get_order": self.get_order, "refund_order": self.refund_order}
```

`StatefulFake` deep-copies `initial_state` into `self.state`; each replay gets a
fresh copy. A fake registered for a tool name takes precedence over recorded
calls. After the run, `world_state` is a copy of `fake.state` (or
`scenario.initial_state` when no fakes factory is supplied).

## CLI

```bash
uv run bv replay <scenario.yaml> \
  --agent package.module:function \
  [--fakes package.module:function] \
  [--json]
```

Examples:

```bash
# Recorded replay only: the agent observes get_order from the scenario.
uv run bv replay src/blackvariant/examples/refund_scenario_already_refunded.yaml \
  --agent blackvariant.examples.refund_agent:replay_entrypoint

# Full stateful fake world: refund_order mutates the fake store, so state_equals passes.
uv run bv replay src/blackvariant/examples/refund_scenario.yaml \
  --agent blackvariant.examples.refund_agent:replay_entrypoint \
  --fakes blackvariant.examples.refund_fakes:make_fake_world
```

Output is a short human summary by default (`PASS`/`FAIL`, status, error,
answer, step count, per-check lines, flags). `--json` prints the full result
object with keys `scenario`, `passed`, `status`, `error`, `final_answer`,
`steps`, `checks`, `flags` and `world_state`.

Exit codes: `0` pass, `1` failed checks or runtime error (including
`RealSideEffectError` and fatal unmatched calls), `2` invalid scenario file,
bad entry point or invalid fakes setup.
