import { readdirSync, readFileSync } from "node:fs";
import { join, relative, resolve } from "node:path";

import { describe, expect, it } from "vitest";

const SRC = resolve(process.cwd(), "src");

const FORBIDDEN: { pattern: RegExp; reason: string }[] = [
  { pattern: /gradient\(/i, reason: "gradients are not part of the design system" },
  { pattern: /box-shadow/i, reason: "decorative shadows are not part of the design system" },
  { pattern: /backdrop-filter/i, reason: "glassmorphism is not part of the design system" },
  { pattern: /text-shadow/i, reason: "text shadows are not part of the design system" },
  { pattern: /filter\s*:\s*blur/i, reason: "blur filters are not part of the design system" },
];

function collectSourceFiles(dir: string): string[] {
  const files: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) {
      if (entry.name === "test" || entry.name === "__snapshots__") continue;
      files.push(...collectSourceFiles(full));
    } else if (/\.(css|tsx?|jsx?)$/.test(entry.name) && !/\.test\.(ts|tsx)$/.test(entry.name)) {
      files.push(full);
    }
  }
  return files;
}

describe("design system guard", () => {
  const files = collectSourceFiles(SRC);

  it("finds source files to scan", () => {
    expect(files.length).toBeGreaterThan(10);
  });

  it.each(FORBIDDEN)("rejects $pattern ($reason)", ({ pattern }) => {
    const violations: string[] = [];
    for (const file of files) {
      const content = readFileSync(file, "utf8");
      const lines = content.split(/\r?\n/);
      lines.forEach((line, index) => {
        if (pattern.test(line)) {
          violations.push(`${relative(SRC, file)}:${String(index + 1)}: ${line.trim()}`);
        }
      });
    }
    expect(violations).toEqual([]);
  });
});
