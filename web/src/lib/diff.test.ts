import { describe, expect, it } from "vitest";

import type { JsonValue, Step, ToolCallStep } from "../api/types";
import {
  diffJson,
  diffToolSequence,
  extractToolCalls,
  jsonEqual,
  previewJson,
  type ToolSequenceEntry,
} from "./diff";

function call(name: string, args: Record<string, JsonValue> = {}): ToolSequenceEntry {
  return { stepIndex: 0, name, arguments: args, status: "ok" };
}

function toolStep(overrides: Partial<ToolCallStep>): Step {
  return {
    type: "tool_call",
    index: 1,
    name: "get_order",
    arguments: { order_id: "ORD-1" },
    result: { ok: true },
    status: "ok",
    ...overrides,
  };
}

describe("extractToolCalls", () => {
  it("returns only tool steps with defaults for optional fields", () => {
    const steps: Step[] = [
      {
        type: "model_call",
        index: 0,
        provider: "scripted",
        model: "m",
        messages: [{ role: "user", content: "hi" }],
        response: { role: "assistant", content: "hello" },
      },
      toolStep({ index: 1 }),
      toolStep({ index: 2, name: "refund_order", arguments: undefined, status: "error" }),
    ];
    expect(extractToolCalls(steps)).toEqual([
      { stepIndex: 1, name: "get_order", arguments: { order_id: "ORD-1" }, status: "ok" },
      { stepIndex: 2, name: "refund_order", arguments: {}, status: "error" },
    ]);
  });
});

describe("diffToolSequence", () => {
  it("marks identical sequences as matches", () => {
    const ops = diffToolSequence(
      [call("get_order"), call("refund_order")],
      [call("get_order"), call("refund_order")],
    );
    expect(ops.map((op) => op.kind)).toEqual(["match", "match"]);
  });

  it("detects removed, added and reordered tool calls", () => {
    const ops = diffToolSequence(
      [call("get_order"), call("refund_order"), call("send_email")],
      [call("get_order"), call("send_email"), call("notify_customer")],
    );
    expect(ops.map((op) => [op.kind, op.name])).toEqual([
      ["match", "get_order"],
      ["removed", "refund_order"],
      ["match", "send_email"],
      ["added", "notify_customer"],
    ]);
  });

  it("keeps repeated tool names aligned in order", () => {
    const ops = diffToolSequence(
      [call("search"), call("search"), call("refund")],
      [call("search"), call("refund")],
    );
    expect(ops.map((op) => [op.kind, op.name])).toEqual([
      ["match", "search"],
      ["removed", "search"],
      ["match", "refund"],
    ]);
  });

  it("handles an empty baseline or candidate", () => {
    expect(diffToolSequence([], [call("a")]).map((op) => op.kind)).toEqual(["added"]);
    expect(diffToolSequence([call("a")], []).map((op) => op.kind)).toEqual(["removed"]);
    expect(diffToolSequence([], [])).toEqual([]);
  });
});

describe("diffJson", () => {
  it("reports added, removed and changed leaves with readable paths", () => {
    const baseline: JsonValue = {
      order_id: "ORD-1",
      amount_cents: 4999,
      dry_run: true,
      nested: { keep: 1, drop: "x" },
      "odd.key": { value: 1 },
    };
    const candidate: JsonValue = {
      order_id: "ORD-1",
      amount_cents: 5999,
      nested: { keep: 1, add: [1, 2] },
      "odd.key": { value: 2 },
    };
    expect(diffJson(baseline, candidate)).toEqual([
      { path: "amount_cents", kind: "changed", baseline: 4999, candidate: 5999 },
      { path: "dry_run", kind: "removed", baseline: true },
      { path: "nested.add", kind: "added", candidate: [1, 2] },
      { path: "nested.drop", kind: "removed", baseline: "x" },
      {
        path: '["odd.key"].value',
        kind: "changed",
        baseline: 1,
        candidate: 2,
      },
    ]);
  });

  it("reports no entries for objects with different key order", () => {
    expect(diffJson({ a: 1, b: [1, { c: 2 }] }, { b: [1, { c: 2 }], a: 1 })).toEqual([]);
  });

  it("compares arrays as whole values", () => {
    expect(diffJson({ items: [1, 2] }, { items: [1, 2] })).toEqual([]);
    expect(diffJson({ items: [1, 2] }, { items: [2, 1] })).toEqual([
      { path: "items", kind: "changed", baseline: [1, 2], candidate: [2, 1] },
    ]);
  });

  it("handles null, type changes and root scalar values", () => {
    expect(diffJson(null, { a: 1 })).toEqual([
      { path: "(arguments)", kind: "changed", baseline: null, candidate: { a: 1 } },
    ]);
    expect(diffJson({ a: null }, { a: "x" })).toEqual([
      { path: "a", kind: "changed", baseline: null, candidate: "x" },
    ]);
    expect(jsonEqual({ a: 1 }, { a: 1, b: 2 })).toBe(false);
    expect(jsonEqual([1], { "0": 1 })).toBe(false);
  });
});

describe("previewJson", () => {
  it("returns compact JSON and truncates long values", () => {
    expect(previewJson({ order_id: "ORD-1", amount_cents: 4999 })).toBe(
      '{"order_id":"ORD-1","amount_cents":4999}',
    );
    expect(previewJson(undefined)).toBe("null");
    const clipped = previewJson({ text: "x".repeat(200) }, 40);
    expect(clipped).toHaveLength(40);
    expect(clipped.endsWith("…")).toBe(true);
  });
});
