import type { Verdict } from "../api/types";
import type { BadgeTone } from "../design";

export const VERDICT_ORDER: readonly Verdict[] = ["regression", "flaky", "improved", "pass"];

export const VERDICT_LABELS: Record<Verdict, string> = {
  pass: "Pass",
  regression: "Regression",
  flaky: "Flaky",
  improved: "Improved",
};

export const VERDICT_TONES: Record<Verdict, BadgeTone> = {
  pass: "success",
  regression: "danger",
  flaky: "warning",
  improved: "accent",
};
