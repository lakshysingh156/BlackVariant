import { describe, expect, it } from "vitest";

import { composite, contrastRatio, loadTokens, parseColor, themeColor } from "../test/contrast";

const tokens = loadTokens();
const themes = ["dark", "light"] as const;

function ratio(theme: (typeof themes)[number], foreground: string, background: string): number {
  return contrastRatio(
    parseColor(themeColor(tokens, theme, foreground)),
    parseColor(themeColor(tokens, theme, background)),
  );
}

function ratioOverSoft(
  theme: (typeof themes)[number],
  foreground: string,
  soft: string,
  surface: string,
): number {
  const base = parseColor(themeColor(tokens, theme, surface));
  const fill = composite(parseColor(themeColor(tokens, theme, soft)), base);
  return contrastRatio(parseColor(themeColor(tokens, theme, foreground)), fill);
}

describe.each(themes)("colour tokens (%s theme)", (theme) => {
  const surfaces = ["--bv-bg", "--bv-surface", "--bv-surface-2"];

  describe.each(surfaces)("text on %s meets WCAG AA (4.5:1)", (surface) => {
    const inks = [
      "--bv-fg",
      "--bv-muted",
      "--bv-subtle",
      "--bv-accent",
      "--bv-success",
      "--bv-warning",
      "--bv-danger",
    ];

    it.each(inks)("%s", (ink) => {
      expect(ratio(theme, ink, surface)).toBeGreaterThanOrEqual(4.5);
    });
  });

  it("primary button text meets AA", () => {
    expect(ratio(theme, "--bv-primary-fg", "--bv-primary-bg")).toBeGreaterThanOrEqual(4.5);
  });

  it("danger button text meets AA", () => {
    expect(ratio(theme, "--bv-danger-ink", "--bv-danger")).toBeGreaterThanOrEqual(4.5);
  });

  it("accent ink meets AA", () => {
    expect(ratio(theme, "--bv-accent-ink", "--bv-accent")).toBeGreaterThanOrEqual(4.5);
  });

  it("hover states keep AA", () => {
    expect(ratio(theme, "--bv-primary-fg", "--bv-primary-bg-hover")).toBeGreaterThanOrEqual(4.5);
    expect(ratio(theme, "--bv-danger-ink", "--bv-danger-hover")).toBeGreaterThanOrEqual(4.5);
  });

  describe("soft badge fills keep AA text on --bv-surface", () => {
    const pairs: [string, string][] = [
      ["--bv-accent", "--bv-accent-soft"],
      ["--bv-success", "--bv-success-soft"],
      ["--bv-warning", "--bv-warning-soft"],
      ["--bv-danger", "--bv-danger-soft"],
    ];

    it.each(pairs)("%s on %s", (ink, soft) => {
      expect(ratioOverSoft(theme, ink, soft, "--bv-surface")).toBeGreaterThanOrEqual(4.5);
    });
  });

  it("status dots and focus ring meet 3:1 against surfaces", () => {
    for (const surface of ["--bv-bg", "--bv-surface"]) {
      expect(ratio(theme, "--bv-success", surface)).toBeGreaterThanOrEqual(3);
      expect(ratio(theme, "--bv-warning", surface)).toBeGreaterThanOrEqual(3);
      expect(ratio(theme, "--bv-danger", surface)).toBeGreaterThanOrEqual(3);
      expect(ratio(theme, "--bv-accent", surface)).toBeGreaterThanOrEqual(3);
      expect(ratio(theme, "--bv-focus-ring", surface)).toBeGreaterThanOrEqual(3);
    }
  });

  it("placeholder-style subtle ink is still readable on inputs (--bv-surface)", () => {
    expect(ratio(theme, "--bv-subtle", "--bv-surface")).toBeGreaterThanOrEqual(4.5);
  });
});

describe("token file", () => {
  it("defines every non-colour token in the dark root block", () => {
    for (const token of [
      "--bv-font-sans",
      "--bv-font-mono",
      "--bv-radius-md",
      "--bv-radius-xl",
      "--bv-space-4",
      "--bv-control-md",
      "--bv-duration-base",
      "--bv-z-modal",
      "--bv-content-max",
    ]) {
      expect(tokens.dark[token]).toBeTruthy();
    }
  });

  it("only overrides tokens that exist in the dark block", () => {
    for (const key of Object.keys(tokens.light)) {
      expect(tokens.dark[key]).toBeDefined();
    }
  });
});
