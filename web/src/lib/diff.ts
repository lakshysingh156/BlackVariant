import type { JsonValue, Step, ToolCallStep } from "../api/types";

export interface ToolSequenceEntry {
  stepIndex: number;
  name: string;
  arguments: Record<string, JsonValue>;
  status: "ok" | "error";
}

export type SequenceOp =
  | { kind: "match"; name: string; baseline: ToolSequenceEntry; candidate: ToolSequenceEntry }
  | { kind: "removed"; name: string; baseline: ToolSequenceEntry }
  | { kind: "added"; name: string; candidate: ToolSequenceEntry };

export function previewJson(value: JsonValue | undefined, maxLength = 140): string {
  const text = JSON.stringify(value ?? null) ?? "null";
  if (text.length <= maxLength) return text;
  return `${text.slice(0, maxLength - 1)}…`;
}

export function isToolCallStep(step: Step): step is ToolCallStep {
  return step.type === "tool_call";
}

export function extractToolCalls(steps: readonly Step[]): ToolSequenceEntry[] {
  const calls: ToolSequenceEntry[] = [];
  for (const step of steps) {
    if (!isToolCallStep(step)) continue;
    calls.push({
      stepIndex: step.index,
      name: step.name,
      arguments: step.arguments ?? {},
      status: step.status === "error" ? "error" : "ok",
    });
  }
  return calls;
}

/**
 * Align two tool-call sequences by tool name using a longest-common-subsequence
 * table. Ties prefer removing from the baseline before adding from the candidate
 * so the output stays deterministic.
 */
export function diffToolSequence(
  baseline: readonly ToolSequenceEntry[],
  candidate: readonly ToolSequenceEntry[],
): SequenceOp[] {
  const rows = baseline.length;
  const cols = candidate.length;
  const lcs: number[][] = Array.from({ length: rows + 1 }, () =>
    Array.from({ length: cols + 1 }, () => 0),
  );
  for (let i = rows - 1; i >= 0; i -= 1) {
    for (let j = cols - 1; j >= 0; j -= 1) {
      const base = baseline[i];
      const next = candidate[j];
      const row = lcs[i];
      const nextRow = lcs[i + 1];
      if (!row || !nextRow) continue;
      if (base && next && base.name === next.name) {
        row[j] = (nextRow[j + 1] ?? 0) + 1;
      } else {
        row[j] = Math.max(nextRow[j] ?? 0, row[j + 1] ?? 0);
      }
    }
  }

  const ops: SequenceOp[] = [];
  let i = 0;
  let j = 0;
  while (i < rows && j < cols) {
    const base = baseline[i];
    const next = candidate[j];
    if (!base || !next) break;
    if (base.name === next.name) {
      ops.push({ kind: "match", name: base.name, baseline: base, candidate: next });
      i += 1;
      j += 1;
    } else if ((lcs[i + 1]?.[j] ?? 0) >= (lcs[i]?.[j + 1] ?? 0)) {
      ops.push({ kind: "removed", name: base.name, baseline: base });
      i += 1;
    } else {
      ops.push({ kind: "added", name: next.name, candidate: next });
      j += 1;
    }
  }
  while (i < rows) {
    const base = baseline[i];
    if (base) ops.push({ kind: "removed", name: base.name, baseline: base });
    i += 1;
  }
  while (j < cols) {
    const next = candidate[j];
    if (next) ops.push({ kind: "added", name: next.name, candidate: next });
    j += 1;
  }
  return ops;
}

export type DiffEntry =
  | { path: string; kind: "added"; candidate: JsonValue }
  | { path: string; kind: "removed"; baseline: JsonValue }
  | { path: string; kind: "changed"; baseline: JsonValue; candidate: JsonValue };

function isPlainObject(value: JsonValue | undefined): value is { [key: string]: JsonValue } {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function joinPath(prefix: string, key: string): string {
  const segment = /^[A-Za-z_][A-Za-z0-9_]*$/.test(key) ? key : `[${JSON.stringify(key)}]`;
  if (segment.startsWith("[")) {
    return `${prefix}${segment}`;
  }
  return prefix ? `${prefix}.${segment}` : segment;
}

export function jsonEqual(left: JsonValue | undefined, right: JsonValue | undefined): boolean {
  if (left === right) return true;
  if (left === undefined || right === undefined) return false;
  if (Array.isArray(left) || Array.isArray(right)) {
    if (!Array.isArray(left) || !Array.isArray(right) || left.length !== right.length) {
      return false;
    }
    return left.every((item, index) => jsonEqual(item, right[index]));
  }
  if (isPlainObject(left) || isPlainObject(right)) {
    if (!isPlainObject(left) || !isPlainObject(right)) return false;
    const leftKeys = Object.keys(left);
    const rightKeys = Object.keys(right);
    if (leftKeys.length !== rightKeys.length) return false;
    return leftKeys.every(
      (key) => Object.prototype.hasOwnProperty.call(right, key) && jsonEqual(left[key], right[key]),
    );
  }
  return false;
}

export function diffJson(baseline: JsonValue, candidate: JsonValue): DiffEntry[] {
  const entries: DiffEntry[] = [];
  const walk = (prefix: string, left: JsonValue, right: JsonValue): void => {
    if (jsonEqual(left, right)) return;
    if (isPlainObject(left) && isPlainObject(right)) {
      const keys = Array.from(new Set([...Object.keys(left), ...Object.keys(right)])).sort();
      for (const key of keys) {
        const path = joinPath(prefix, key);
        const inLeft = Object.prototype.hasOwnProperty.call(left, key);
        const inRight = Object.prototype.hasOwnProperty.call(right, key);
        if (inLeft && !inRight) {
          entries.push({ path, kind: "removed", baseline: left[key] ?? null });
        } else if (!inLeft && inRight) {
          entries.push({ path, kind: "added", candidate: right[key] ?? null });
        } else {
          walk(path, left[key] ?? null, right[key] ?? null);
        }
      }
      return;
    }
    entries.push({
      path: prefix || "(arguments)",
      kind: "changed",
      baseline: left,
      candidate: right,
    });
  };
  walk("", baseline, candidate);
  return entries;
}
