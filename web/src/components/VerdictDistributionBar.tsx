import type { Verdict } from "../api/types";

interface VerdictDistributionBarProps {
  pass: number;
  regression: number;
  flaky: number;
  improved: number;
  width?: number;
  height?: number;
}

const SEGMENTS: readonly { key: Verdict; color: string; label: string }[] = [
  { key: "pass", color: "var(--bv-success)", label: "pass" },
  { key: "improved", color: "var(--bv-accent)", label: "improved" },
  { key: "flaky", color: "var(--bv-warning)", label: "flaky" },
  { key: "regression", color: "var(--bv-danger)", label: "regression" },
];

export function VerdictDistributionBar({
  pass,
  regression,
  flaky,
  improved,
  width = 84,
  height = 6,
}: VerdictDistributionBarProps) {
  const counts: Record<Verdict, number> = { pass, regression, flaky, improved };
  const total = pass + regression + flaky + improved;

  if (total <= 0) {
    return (
      <svg
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        aria-label="No scenario verdicts"
        role="img"
      >
        <rect
          x={0}
          y={0}
          width={width}
          height={height}
          rx={height / 2}
          fill="var(--bv-neutral-soft)"
        />
      </svg>
    );
  }

  let offset = 0;
  const rects: { key: Verdict; x: number; w: number; color: string }[] = [];
  for (const seg of SEGMENTS) {
    const count = counts[seg.key];
    if (count <= 0) continue;
    const segWidth = Math.max(2, (count / total) * width);
    const clamped = Math.min(segWidth, width - offset);
    if (clamped > 0) {
      rects.push({ key: seg.key, x: offset, w: clamped, color: seg.color });
      offset += clamped;
    }
  }

  const summary = SEGMENTS.filter((s) => counts[s.key] > 0)
    .map((s) => `${counts[s.key]} ${s.label}`)
    .join(", ");

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      aria-label={`Verdict mix: ${summary}`}
      role="img"
    >
      <rect
        x={0}
        y={0}
        width={width}
        height={height}
        rx={height / 2}
        fill="var(--bv-neutral-soft)"
      />
      {rects.map((r) => (
        <rect key={r.key} x={r.x} y={0} width={r.w} height={height} rx={1.5} fill={r.color} />
      ))}
    </svg>
  );
}
