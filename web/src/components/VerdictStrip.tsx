import type { Verdict } from "../api/types";
import { cx } from "../lib/cx";
import { VERDICT_LABELS } from "../lib/verdict";
import styles from "./VerdictStrip.module.css";

export interface VerdictStripPoint {
  verdict: Verdict;
  label?: string;
}

export interface VerdictStripProps {
  /** Points newest-first, as the API returns them. The strip draws oldest to newest. */
  points: readonly VerdictStripPoint[];
  label?: string;
}

export function VerdictStrip({ points, label }: VerdictStripProps) {
  if (points.length === 0) {
    return <span className={styles.empty}>No verdicts</span>;
  }
  const chronological = [...points].reverse();
  const description = chronological
    .map((point) => point.label ?? VERDICT_LABELS[point.verdict])
    .join(", ");
  const accessibleLabel = label
    ? `${label}, oldest to newest: ${description}`
    : `Verdicts, oldest to newest: ${description}`;
  return (
    <div className={styles.strip} role="img" aria-label={accessibleLabel}>
      {chronological.map((point, index) => (
        <span
          key={`${point.verdict}-${String(index)}`}
          className={cx(styles.segment, styles[point.verdict])}
          title={point.label ?? VERDICT_LABELS[point.verdict]}
        />
      ))}
    </div>
  );
}
