import type { TrendPoint } from "../api/types";

interface TrendSparklineProps {
  points: readonly TrendPoint[];
  width?: number;
  height?: number;
}

export function TrendSparkline({ points, width = 92, height = 22 }: TrendSparklineProps) {
  if (points.length === 0) {
    return null;
  }

  // Points arrive newest-first in the API; plot oldest -> newest left-to-right.
  const ordered = [...points].reverse();
  const padX = 3;
  const padY = 4;
  const innerW = width - padX * 2;
  const innerH = height - padY * 2;

  const coords = ordered.map((pt, index) => {
    const x = ordered.length === 1 ? width / 2 : padX + (index / (ordered.length - 1)) * innerW;
    const rate = Math.max(0, Math.min(1, pt.candidate_pass_rate));
    const y = padY + (1 - rate) * innerH;
    return { x, y, rate, verdict: pt.verdict };
  });

  const latest = coords[coords.length - 1];
  const strokeColor =
    latest?.verdict === "regression"
      ? "var(--bv-danger)"
      : latest?.verdict === "flaky"
        ? "var(--bv-warning)"
        : latest?.verdict === "improved"
          ? "var(--bv-accent)"
          : "var(--bv-success)";

  const polylinePoints = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      aria-label={`Candidate pass rate across last ${ordered.length} runs`}
      role="img"
    >
      <line
        x1={padX}
        y1={height / 2}
        x2={width - padX}
        y2={height / 2}
        stroke="var(--bv-border)"
        strokeDasharray="2 2"
        strokeWidth="1"
      />
      {coords.length > 1 ? (
        <polyline
          fill="none"
          stroke={strokeColor}
          strokeWidth="1.5"
          strokeLinecap="round"
          strokeLinejoin="round"
          points={polylinePoints}
        />
      ) : null}
      {latest ? <circle cx={latest.x} cy={latest.y} r="2.5" fill={strokeColor} /> : null}
    </svg>
  );
}
