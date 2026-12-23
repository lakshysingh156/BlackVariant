import { Badge } from "../design";
import { VERDICT_LABELS, VERDICT_TONES } from "../lib/verdict";
import type { Verdict } from "../api/types";

export function VerdictBadge({ verdict }: { verdict: Verdict }) {
  return <Badge tone={VERDICT_TONES[verdict]}>{VERDICT_LABELS[verdict]}</Badge>;
}
