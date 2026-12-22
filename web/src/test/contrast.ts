import { readFileSync } from "node:fs";
import { resolve } from "node:path";

export interface ThemeTokens {
  dark: Record<string, string>;
  light: Record<string, string>;
}

// Vitest runs with the web package as its root, so cwd is stable.
const TOKENS_PATH = resolve(process.cwd(), "src/styles/tokens.css");

function parseBlock(css: string, selector: string): Record<string, string> {
  const start = css.indexOf(selector);
  if (start === -1) {
    throw new Error(`Selector ${selector} not found in tokens.css`);
  }
  const open = css.indexOf("{", start);
  const close = css.indexOf("}", open);
  const block = css.slice(open + 1, close);
  const values: Record<string, string> = {};
  for (const match of block.matchAll(/(--bv-[a-z0-9-]+)\s*:\s*([^;]+);/g)) {
    const name = match[1];
    const value = match[2];
    if (name && value) {
      values[name] = value.trim();
    }
  }
  return values;
}

export function loadTokens(): ThemeTokens {
  const css = readFileSync(TOKENS_PATH, "utf8");
  const dark = parseBlock(css, ":root {");
  const lightBlockIndex = css.indexOf(':root[data-theme="light"]');
  if (lightBlockIndex === -1) {
    throw new Error('Selector :root[data-theme="light"] not found in tokens.css');
  }
  const lightOverrides = parseBlock(css, ':root[data-theme="light"]');
  return { dark, light: { ...dark, ...lightOverrides } };
}

export function themeColor(tokens: ThemeTokens, theme: "dark" | "light", name: string): string {
  const value = tokens[theme][name];
  if (!value) {
    throw new Error(`Token ${name} is not defined for ${theme}`);
  }
  return value;
}

interface Rgba {
  r: number;
  g: number;
  b: number;
  a: number;
}

export function parseColor(value: string): Rgba {
  const hex = /^#([0-9a-f]{6})$/i.exec(value);
  if (hex?.[1]) {
    const int = Number.parseInt(hex[1], 16);
    return { r: (int >> 16) & 255, g: (int >> 8) & 255, b: int & 255, a: 1 };
  }
  const rgba = /^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+)\s*)?\)$/i.exec(value);
  if (rgba) {
    return {
      r: Number(rgba[1]),
      g: Number(rgba[2]),
      b: Number(rgba[3]),
      a: rgba[4] === undefined ? 1 : Number(rgba[4]),
    };
  }
  throw new Error(`Unsupported colour value: ${value}`);
}

export function composite(fg: Rgba, bg: Rgba): Rgba {
  return {
    r: Math.round(fg.r * fg.a + bg.r * (1 - fg.a)),
    g: Math.round(fg.g * fg.a + bg.g * (1 - fg.a)),
    b: Math.round(fg.b * fg.a + bg.b * (1 - fg.a)),
    a: 1,
  };
}

function channel(value: number): number {
  const c = value / 255;
  return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
}

export function luminance(color: Rgba): number {
  return 0.2126 * channel(color.r) + 0.7152 * channel(color.g) + 0.0722 * channel(color.b);
}

export function contrastRatio(foreground: Rgba, background: Rgba): number {
  const fg = composite(foreground, background);
  const bg = composite(background, { r: 0, g: 0, b: 0, a: 1 });
  const l1 = luminance(fg);
  const l2 = luminance(bg);
  const lighter = Math.max(l1, l2);
  const darker = Math.min(l1, l2);
  return (lighter + 0.05) / (darker + 0.05);
}
