import { describe, expect, it } from "vitest";

import {
  formatNoiseMargin,
  formatPercent,
  formatScore,
  formatTimestamp,
  formatTimestampParts,
  maskKey,
  pluralize,
  shortId,
} from "./format";
import { VERDICT_LABELS, VERDICT_ORDER, VERDICT_TONES } from "./verdict";

describe("formatting helpers", () => {
  it("formats UTC timestamps", () => {
    expect(formatTimestamp("2026-12-22T10:00:00Z")).toBe("Dec 22, 2026, 10:00 UTC");
    expect(formatTimestamp("2026-01-05T23:59:00Z")).toBe("Jan 5, 2026, 23:59 UTC");
    expect(formatTimestamp("not-a-date")).toBe("not-a-date");
    expect(formatTimestampParts("2026-12-22T10:00:00Z")).toEqual({
      date: "Dec 22, 2026",
      time: "10:00 UTC",
    });
    expect(formatTimestampParts("not-a-date")).toEqual({ date: "not-a-date", time: "" });
  });

  it("formats pass rates without trailing noise", () => {
    expect(formatPercent(0)).toBe("0%");
    expect(formatPercent(1)).toBe("100%");
    expect(formatPercent(0.8)).toBe("80%");
    expect(formatPercent(2 / 3)).toBe("66.7%");
  });

  it("formats scores and noise margins", () => {
    expect(formatScore(0.96)).toBe("0.96");
    expect(formatScore(0)).toBe("0.00");
    expect(formatNoiseMargin(0)).toBe("stable baseline");
    expect(formatNoiseMargin(0.4321)).toBe("noise ±0.43");
  });

  it("shortens ids, masks keys and pluralizes counts", () => {
    expect(shortId("0190f3a0-0000-7000-8000-000000000001")).toBe("0190f3a0");
    expect(maskKey("bv_test_key_1234")).toBe("bv_test_…1234");
    expect(maskKey("short")).toBe("sho…");
    expect(pluralize(1, "run")).toBe("1 run");
    expect(pluralize(0, "run")).toBe("0 runs");
    expect(pluralize(3, "scenario")).toBe("3 scenarios");
  });
});

describe("verdict mapping", () => {
  it("follows the design contract for labels and tones", () => {
    expect(VERDICT_ORDER).toEqual(["regression", "flaky", "improved", "pass"]);
    expect(VERDICT_LABELS).toEqual({
      pass: "Pass",
      regression: "Regression",
      flaky: "Flaky",
      improved: "Improved",
    });
    expect(VERDICT_TONES).toEqual({
      pass: "success",
      regression: "danger",
      flaky: "warning",
      improved: "accent",
    });
  });
});
