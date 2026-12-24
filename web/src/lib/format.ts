const dateFormatter = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});

const timeFormatter = new Intl.DateTimeFormat("en-US", {
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
  timeZone: "UTC",
});

export function formatTimestampParts(iso: string): { date: string; time: string } {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return { date: iso, time: "" };
  }
  return { date: dateFormatter.format(date), time: `${timeFormatter.format(date)} UTC` };
}

export function formatTimestamp(iso: string): string {
  const parts = formatTimestampParts(iso);
  return parts.time ? `${parts.date}, ${parts.time}` : parts.date;
}

export function formatPercent(rate: number): string {
  const percent = Math.round(rate * 1000) / 10;
  return `${Number.isInteger(percent) ? percent.toFixed(0) : percent.toFixed(1)}%`;
}

export function formatScore(score: number): string {
  return score.toFixed(2);
}

export function formatNoiseMargin(margin: number): string {
  return margin > 0 ? `noise ±${margin.toFixed(2)}` : "stable baseline";
}

export function shortId(id: string): string {
  return id.slice(0, 8);
}

export function maskKey(key: string): string {
  if (key.length <= 12) {
    return `${key.slice(0, 3)}…`;
  }
  return `${key.slice(0, 8)}…${key.slice(-4)}`;
}

export function pluralize(count: number, singular: string, plural = `${singular}s`): string {
  return `${String(count)} ${count === 1 ? singular : plural}`;
}

const costFormatter = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 2,
  maximumFractionDigits: 6,
});

export function formatCost(costUsd: number | null): string {
  if (costUsd === null) return "-";
  return costFormatter.format(costUsd);
}

function trimDecimal(value: number, maxFractionDigits: number): string {
  const rounded = Number(value.toFixed(maxFractionDigits));
  return String(rounded);
}

export function formatLatency(latencyMs: number | null): string {
  if (latencyMs === null) return "-";
  if (latencyMs < 1000) return `${trimDecimal(latencyMs, 1)} ms`;
  return `${trimDecimal(latencyMs / 1000, 2)} s`;
}
