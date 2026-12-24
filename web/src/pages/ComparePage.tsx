import { useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { ApiError } from "../api/client";
import { getRunScenarioComparison } from "../api/runs";
import type {
  JsonValue,
  RepeatCheck,
  RunItemDetail,
  RunScenarioComparison,
  Step,
} from "../api/types";
import { VerdictBadge } from "../components/VerdictBadge";
import {
  Badge,
  Button,
  DropdownMenu,
  DropdownTrigger,
  Table,
  TBody,
  Td,
  Th,
  THead,
  Tr,
} from "../design";
import { cx } from "../lib/cx";
import {
  diffJson,
  diffToolSequence,
  extractToolCalls,
  previewJson,
  type DiffEntry,
  type SequenceOp,
} from "../lib/diff";
import {
  formatCost,
  formatLatency,
  formatNoiseMargin,
  formatPercent,
  formatScore,
  pluralize,
  shortId,
} from "../lib/format";
import shared from "../styles/console.module.css";
import styles from "./ComparePage.module.css";

function pickBaselineRepeat(items: readonly RunItemDetail[]): number | null {
  return items.find((item) => item.passed)?.repeat_index ?? items[0]?.repeat_index ?? null;
}

function pickCandidateRepeat(items: readonly RunItemDetail[]): number | null {
  return items.find((item) => !item.passed)?.repeat_index ?? items[0]?.repeat_index ?? null;
}

function CheckResult({ check }: { check: RepeatCheck | null }) {
  if (!check) {
    return <span className={styles.checkMissing}>—</span>;
  }
  return (
    <Badge tone={check.passed ? "success" : "danger"} dot>
      {check.passed ? "Pass" : "Fail"}
    </Badge>
  );
}

interface CheckRow {
  index: number;
  baseline: RepeatCheck | null;
  candidate: RepeatCheck | null;
}

function mergeChecks(baseline: RunItemDetail | null, candidate: RunItemDetail | null): CheckRow[] {
  const baselineChecks = baseline?.checks ?? [];
  const candidateChecks = candidate?.checks ?? [];
  const count = Math.max(baselineChecks.length, candidateChecks.length);
  const rows: CheckRow[] = [];
  for (let position = 0; position < count; position += 1) {
    const left =
      baselineChecks.find((check) => check.index === position) ?? baselineChecks[position] ?? null;
    const right =
      candidateChecks.find((check) => check.index === position) ??
      candidateChecks[position] ??
      null;
    rows.push({ index: left?.index ?? right?.index ?? position, baseline: left, candidate: right });
  }
  return rows;
}

function scopeLabel(scope: "baseline" | "candidate"): string {
  return scope === "baseline" ? "Baseline" : "Candidate";
}

function VariantCard({
  title,
  item,
}: {
  title: "baseline" | "candidate";
  item: RunItemDetail | null;
}) {
  const label = scopeLabel(title);
  if (!item) {
    return (
      <article className={styles.variantCard} aria-label={`${label} repeat`}>
        <div className={styles.variantHead}>
          <h3 className={styles.variantTitle}>{label}</h3>
        </div>
        <p className={styles.mutedText}>No repeat data was recorded for this side.</p>
      </article>
    );
  }
  const passedChecks = item.checks.filter((check) => check.passed).length;
  return (
    <article className={styles.variantCard} aria-label={`${label} repeat`}>
      <div className={styles.variantHead}>
        <h3 className={styles.variantTitle}>{label}</h3>
        <div className={styles.variantBadges}>
          <Badge tone={item.passed ? "success" : "danger"} dot>
            {item.passed ? "Passed" : "Failed"}
          </Badge>
          {item.status === "error" ? <Badge tone="danger">Run error</Badge> : null}
        </div>
      </div>

      <dl className={styles.variantStats}>
        <div className={styles.variantStat}>
          <dt>Repeat</dt>
          <dd>#{item.repeat_index}</dd>
        </div>
        <div className={styles.variantStat}>
          <dt>Steps</dt>
          <dd>{item.step_count}</dd>
        </div>
        <div className={styles.variantStat}>
          <dt>Checks</dt>
          <dd>
            {passedChecks}/{item.checks.length}
          </dd>
        </div>
        <div className={styles.variantStat}>
          <dt>Cost</dt>
          <dd>{formatCost(item.cost_usd)}</dd>
        </div>
        <div className={styles.variantStat}>
          <dt>Latency</dt>
          <dd>{formatLatency(item.latency_ms)}</dd>
        </div>
      </dl>

      {item.error ? (
        <div className={styles.errorBox} role="note">
          <span className={styles.errorLabel}>Run error</span>
          <p className={styles.errorText}>{item.error}</p>
        </div>
      ) : null}

      <div className={styles.answerBlock}>
        <span className={styles.blockLabel}>Final answer</span>
        {item.final_answer ? (
          <p className={styles.answerText}>{item.final_answer}</p>
        ) : (
          <p className={styles.mutedText}>No final answer recorded.</p>
        )}
      </div>

      {item.flags.length > 0 ? (
        <div className={styles.flagsBlock}>
          <span className={styles.blockLabel}>Unmatched tool flags</span>
          <ul className={styles.flagList}>
            {item.flags.map((flag, index) => (
              <li key={`${flag.tool}-${String(index)}`} className={styles.flagItem}>
                <div className={styles.flagHead}>
                  <Badge tone="warning">{flag.policy}</Badge>
                  <span className={styles.flagTool}>{flag.tool}</span>
                </div>
                <span className={styles.flagReason}>{flag.reason}</span>
                <span className={styles.flagArgs}>{previewJson(flag.arguments, 180)}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </article>
  );
}

function argKindClass(kind: DiffEntry["kind"]): string {
  if (kind === "added") return cx(styles.diffKind, styles.kindAdded);
  if (kind === "removed") return cx(styles.diffKind, styles.kindRemoved);
  return cx(styles.diffKind, styles.kindChanged);
}

function argKindLabel(kind: DiffEntry["kind"]): string {
  if (kind === "added") return "+ added";
  if (kind === "removed") return "- removed";
  return "~ changed";
}

function ArgumentChanges({
  baseline,
  candidate,
}: {
  baseline: Record<string, JsonValue>;
  candidate: Record<string, JsonValue>;
}) {
  const entries = diffJson(baseline, candidate);
  if (entries.length === 0) {
    return (
      <div className={styles.argsSame}>
        <span className={styles.argsSameLabel}>Arguments identical</span>
        <span className={styles.argsPreview}>{previewJson(baseline, 200)}</span>
      </div>
    );
  }
  return (
    <ul className={styles.argDiffList} aria-label="Argument changes">
      {entries.map((entry, index) => (
        <li key={`${entry.path}-${entry.kind}-${String(index)}`} className={styles.argDiffItem}>
          <span className={argKindClass(entry.kind)}>{argKindLabel(entry.kind)}</span>
          <span className={styles.argPath}>{entry.path}</span>
          {entry.kind === "changed" ? (
            <>
              <span className={styles.argValue}>{previewJson(entry.baseline, 80)}</span>
              <span className={styles.argArrow} aria-hidden="true">
                →
              </span>
              <span className="bv-visually-hidden">to</span>
              <span className={styles.argValue}>{previewJson(entry.candidate, 80)}</span>
            </>
          ) : (
            <span className={styles.argValue}>
              {previewJson(entry.kind === "added" ? entry.candidate : entry.baseline, 120)}
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}

function opBadgeTone(kind: SequenceOp["kind"]): "neutral" | "danger" | "accent" {
  if (kind === "removed") return "danger";
  if (kind === "added") return "accent";
  return "neutral";
}

function opLabel(kind: SequenceOp["kind"]): string {
  if (kind === "removed") return "Removed";
  if (kind === "added") return "Added";
  return "Match";
}

function opStepMeta(op: SequenceOp): string {
  if (op.kind === "match") {
    return `baseline step ${op.baseline.stepIndex} → candidate step ${op.candidate.stepIndex}`;
  }
  if (op.kind === "removed") {
    return `baseline step ${op.baseline.stepIndex} · missing in candidate`;
  }
  return `candidate step ${op.candidate.stepIndex} · not in baseline`;
}

function ToolSequenceDiff({
  baseline,
  candidate,
}: {
  baseline: readonly ReturnType<typeof extractToolCalls>[number][];
  candidate: readonly ReturnType<typeof extractToolCalls>[number][];
}) {
  const ops = diffToolSequence(baseline, candidate);
  if (ops.length === 0) {
    return <p className={styles.inlineEmpty}>No tool calls were recorded for these repeats.</p>;
  }
  return (
    <div className={styles.diffList} role="list" aria-label="Tool call sequence diff">
      {ops.map((op, index) => {
        const leftArgs = op.kind === "added" ? {} : op.baseline.arguments;
        const rightArgs = op.kind === "removed" ? {} : op.candidate.arguments;
        const statusNote =
          op.kind === "match" && op.baseline.status !== op.candidate.status
            ? `Call status changed: baseline ${op.baseline.status} → candidate ${op.candidate.status}`
            : null;
        return (
          <div
            key={`${op.kind}-${op.name}-${String(index)}`}
            className={cx(
              styles.diffRow,
              op.kind === "removed" && styles.diffRowRemoved,
              op.kind === "added" && styles.diffRowAdded,
            )}
            role="listitem"
          >
            <div className={styles.diffRowHead}>
              <Badge tone={opBadgeTone(op.kind)}>{opLabel(op.kind)}</Badge>
              <span className={styles.diffTool}>{op.name}</span>
              <span className={styles.diffStepMeta}>{opStepMeta(op)}</span>
            </div>
            <div className={styles.diffArgs}>
              {statusNote ? <span className={styles.diffNote}>{statusNote}</span> : null}
              <ArgumentChanges baseline={leftArgs} candidate={rightArgs} />
            </div>
          </div>
        );
      })}
    </div>
  );
}

function summarizeStep(step: Step): string {
  if (step.type === "tool_call") {
    const args = previewJson(step.arguments ?? {}, 72);
    const outcome = step.status === "error" ? `error: ${step.error ?? "unknown"}` : "ok";
    return `${step.name}(${args}) · ${outcome}`;
  }
  const callNames = step.response.tool_calls?.map((call) => call.name).join(", ");
  if (callNames) {
    return `${step.provider} · ${step.model} · calls ${callNames}`;
  }
  const text = (step.response.content ?? "").replace(/\s+/g, " ").trim();
  const clipped = text.length > 90 ? `${text.slice(0, 89)}…` : text;
  return `${step.provider} · ${step.model}${clipped ? ` · ${clipped}` : ""}`;
}

function StepItem({ step }: { step: Step }) {
  const [open, setOpen] = useState(false);
  const payloadId = useId();
  const kindLabel = step.type === "model_call" ? "Model call" : "Tool call";
  return (
    <div className={styles.stepItem}>
      <button
        type="button"
        className={styles.stepButton}
        aria-expanded={open}
        aria-controls={open ? payloadId : undefined}
        onClick={() => setOpen((value) => !value)}
      >
        <span className={styles.stepNumber}>#{step.index}</span>
        <span className={styles.stepKind}>{kindLabel}</span>
        <span className={styles.stepText}>{summarizeStep(step)}</span>
        <span className={styles.stepToggle}>{open ? "Hide payload" : "Show payload"}</span>
      </button>
      {open ? (
        <pre
          id={payloadId}
          className={styles.stepPayload}
          role="region"
          aria-label={`Step ${String(step.index)} payload`}
          tabIndex={0}
        >
          {JSON.stringify(step, null, 2)}
        </pre>
      ) : null}
    </div>
  );
}

function StepColumn({ title, steps }: { title: string; steps: readonly Step[] }) {
  return (
    <div className={styles.stepColumn} role="group" aria-label={`${title} steps`}>
      <div className={styles.stepColumnHead}>
        <h3 className={styles.stepColumnTitle}>{title}</h3>
        <span className={styles.stepColumnMeta}>{pluralize(steps.length, "step")}</span>
      </div>
      {steps.length === 0 ? (
        <p className={styles.inlineEmpty}>No steps recorded for this repeat.</p>
      ) : (
        steps.map((step) => <StepItem key={`${step.type}-${String(step.index)}`} step={step} />)
      )}
    </div>
  );
}

function CompareSkeleton() {
  return (
    <div className={shared.page}>
      <div className={styles.skeleton} role="status" aria-busy="true">
        <span className="bv-visually-hidden">Loading scenario comparison</span>
        <div className={styles.skeletonStrip} aria-hidden="true">
          {[0, 1, 2, 3].map((item) => (
            <span key={item} className={shared.skeletonBar} style={{ flex: 0.6, minWidth: 48 }} />
          ))}
        </div>
        <div className={styles.skeletonGrid} aria-hidden="true">
          {[0, 1].map((card) => (
            <div key={card} className={styles.skeletonCard}>
              <span className={shared.skeletonBar} style={{ width: "30%" }} />
              <span className={shared.skeletonBar} style={{ width: "90%" }} />
              <span className={shared.skeletonBar} style={{ width: "70%" }} />
              <span className={shared.skeletonBar} style={{ width: "55%" }} />
            </div>
          ))}
        </div>
        <div className={styles.skeletonCard} aria-hidden="true">
          {[0, 1, 2, 3].map((row) => (
            <span key={row} className={shared.skeletonBar} style={{ width: `${80 - row * 12}%` }} />
          ))}
        </div>
      </div>
    </div>
  );
}

function CompareView({
  comparison,
  isFetching,
  onRefresh,
}: {
  comparison: RunScenarioComparison;
  isFetching: boolean;
  onRefresh: () => void;
}) {
  const [baselineRepeat, setBaselineRepeat] = useState<number | null>(() =>
    pickBaselineRepeat(comparison.baseline),
  );
  const [candidateRepeat, setCandidateRepeat] = useState<number | null>(() =>
    pickCandidateRepeat(comparison.candidate),
  );

  const baselineItem =
    comparison.baseline.find((item) => item.repeat_index === baselineRepeat) ??
    comparison.baseline[0] ??
    null;
  const candidateItem =
    comparison.candidate.find((item) => item.repeat_index === candidateRepeat) ??
    comparison.candidate[0] ??
    null;
  const selectedBaseline = baselineItem?.repeat_index ?? null;
  const selectedCandidate = candidateItem?.repeat_index ?? null;

  const run = comparison.run;
  const verdict = comparison.verdict;
  const checkRows = mergeChecks(baselineItem, candidateItem);
  const baselineCalls = extractToolCalls(baselineItem?.steps ?? []);
  const candidateCalls = extractToolCalls(candidateItem?.steps ?? []);

  return (
    <div className={shared.page}>
      <div className={styles.crumbs}>
        <Link to="/runs" className={shared.backLink}>
          Runs
        </Link>
        <span aria-hidden="true">/</span>
        <Link to={`/runs/${run.id}`} className={styles.crumbLink} title={run.name}>
          {run.name}
        </Link>
        <span aria-hidden="true">/</span>
        <span className={styles.crumbCurrent}>{verdict.scenario_name}</span>
      </div>

      <header className={shared.pageHeader}>
        <div className={shared.titleGroup}>
          <p className={shared.eyebrow}>Scenario comparison</p>
          <div className={shared.titleRow}>
            <h1 className={shared.title}>{verdict.scenario_name}</h1>
            <VerdictBadge verdict={verdict.verdict} />
            <Badge tone="neutral" mono>
              v{verdict.scenario_version}
            </Badge>
          </div>
          <p className={shared.subtitle}>
            Candidate {run.candidate.name} · run {run.name} · scenario{" "}
            {shortId(verdict.scenario_id)}
          </p>
        </div>
        <div className={shared.headerActions}>
          <Link to={`/scenarios/${verdict.scenario_id}`} className={styles.secondaryLink}>
            Open scenario
          </Link>
          <Link to={`/scenarios/${verdict.scenario_id}/trends`} className={styles.secondaryLink}>
            Scenario trends
          </Link>
          <Button size="sm" variant="secondary" loading={isFetching} onClick={onRefresh}>
            Refresh
          </Button>
        </div>
      </header>

      <section aria-label="Scenario verdict summary">
        <div className={styles.summaryStrip}>
          <div className={styles.stat}>
            <span className={styles.statLabel}>Repeats</span>
            <span className={styles.statValue}>{verdict.repeats}</span>
            <span className={styles.statSub}>per side</span>
          </div>
          <div className={styles.stat}>
            <span className={styles.statLabel}>Baseline</span>
            <span className={styles.statValue}>
              {verdict.baseline_passed}/{verdict.repeats}
            </span>
            <span className={styles.statSub}>{formatPercent(verdict.baseline_pass_rate)} pass</span>
          </div>
          <div className={styles.stat}>
            <span className={styles.statLabel}>Candidate</span>
            <span className={styles.statValue}>
              {verdict.candidate_passed}/{verdict.repeats}
            </span>
            <span className={styles.statSub}>
              {formatPercent(verdict.candidate_pass_rate)} pass
            </span>
          </div>
          <div className={styles.stat}>
            <span className={styles.statLabel}>Flakiness</span>
            <span className={styles.statValue}>{formatScore(verdict.flakiness_score)}</span>
            <span className={styles.statSub}>{formatNoiseMargin(verdict.noise_margin)}</span>
          </div>
        </div>
        <p className={styles.verdictReason}>
          {verdict.reason}{" "}
          {verdict.verdict === "regression"
            ? "This verdict blocks release."
            : "This verdict does not block release."}
        </p>
      </section>

      <section className={shared.section} aria-labelledby="repeats-heading">
        <div className={shared.sectionHead}>
          <div className={shared.sectionTitleGroup}>
            <h2 id="repeats-heading" className={shared.sectionTitle}>
              Selected repeats
            </h2>
            <span className={shared.sectionMeta}>
              {comparison.baseline.length} baseline · {comparison.candidate.length} candidate
            </span>
          </div>
          <div className={styles.repeatSelectors}>
            <div className={styles.selectorGroup}>
              <span className={styles.selectorLabel}>Baseline repeat</span>
              <DropdownMenu
                label="Baseline repeats"
                align="end"
                selectionMode="radio"
                selectedId={
                  selectedBaseline === null ? undefined : `baseline-${String(selectedBaseline)}`
                }
                trigger={
                  <DropdownTrigger
                    className={styles.selectorTrigger}
                    aria-label="Select baseline repeat"
                  >
                    Repeat {selectedBaseline ?? "—"} ·{" "}
                    {baselineItem ? (baselineItem.passed ? "Passed" : "Failed") : "No data"}
                  </DropdownTrigger>
                }
                items={comparison.baseline.map((item) => ({
                  id: `baseline-${String(item.repeat_index)}`,
                  label: `Repeat ${item.repeat_index} · ${item.passed ? "Passed" : "Failed"}${
                    item.status === "error" ? " · error" : ""
                  }`,
                  onSelect: () => setBaselineRepeat(item.repeat_index),
                }))}
              />
            </div>
            <div className={styles.selectorGroup}>
              <span className={styles.selectorLabel}>Candidate repeat</span>
              <DropdownMenu
                label="Candidate repeats"
                align="end"
                selectionMode="radio"
                selectedId={
                  selectedCandidate === null ? undefined : `candidate-${String(selectedCandidate)}`
                }
                trigger={
                  <DropdownTrigger
                    className={styles.selectorTrigger}
                    aria-label="Select candidate repeat"
                  >
                    Repeat {selectedCandidate ?? "—"} ·{" "}
                    {candidateItem ? (candidateItem.passed ? "Passed" : "Failed") : "No data"}
                  </DropdownTrigger>
                }
                items={comparison.candidate.map((item) => ({
                  id: `candidate-${String(item.repeat_index)}`,
                  label: `Repeat ${item.repeat_index} · ${item.passed ? "Passed" : "Failed"}${
                    item.status === "error" ? " · error" : ""
                  }`,
                  onSelect: () => setCandidateRepeat(item.repeat_index),
                }))}
              />
            </div>
          </div>
        </div>

        <div className={styles.variantGrid}>
          <VariantCard title="baseline" item={baselineItem} />
          <VariantCard title="candidate" item={candidateItem} />
        </div>
      </section>

      <section className={shared.section} aria-labelledby="checks-heading">
        <div className={shared.sectionHead}>
          <div className={shared.sectionTitleGroup}>
            <h2 id="checks-heading" className={shared.sectionTitle}>
              Checks
            </h2>
            <span className={shared.sectionMeta}>{checkRows.length} compared</span>
          </div>
        </div>
        {checkRows.length === 0 ? (
          <p className={styles.inlineEmpty}>No checks were recorded for these repeats.</p>
        ) : (
          <Table label="Checks for selected repeats">
            <THead>
              <Tr>
                <Th align="right">#</Th>
                <Th>Check</Th>
                <Th>Baseline</Th>
                <Th>Candidate</Th>
                <Th>Baseline detail</Th>
                <Th>Candidate detail</Th>
              </Tr>
            </THead>
            <TBody>
              {checkRows.map((row) => {
                const leftType = row.baseline?.type;
                const rightType = row.candidate?.type;
                const typeLabel =
                  leftType && rightType && leftType !== rightType
                    ? `${leftType} → ${rightType}`
                    : (rightType ?? leftType ?? "—");
                return (
                  <Tr key={row.index}>
                    <Td align="right" numeric>
                      {row.index}
                    </Td>
                    <Td>
                      <span className={styles.checkType}>{typeLabel}</span>
                    </Td>
                    <Td>
                      <CheckResult check={row.baseline} />
                    </Td>
                    <Td>
                      <CheckResult check={row.candidate} />
                    </Td>
                    <Td>
                      <div className={styles.checkDetail}>
                        {row.baseline ? row.baseline.detail || "No detail recorded." : "—"}
                      </div>
                    </Td>
                    <Td>
                      <div className={styles.checkDetail}>
                        {row.candidate ? row.candidate.detail || "No detail recorded." : "—"}
                      </div>
                    </Td>
                  </Tr>
                );
              })}
            </TBody>
          </Table>
        )}
      </section>

      <section className={shared.section} aria-labelledby="tools-heading">
        <div className={shared.sectionHead}>
          <div className={shared.sectionTitleGroup}>
            <h2 id="tools-heading" className={shared.sectionTitle}>
              Tool call sequence
            </h2>
            <span className={shared.sectionMeta}>
              {baselineCalls.length} baseline calls vs {candidateCalls.length} candidate calls
            </span>
          </div>
        </div>
        <ToolSequenceDiff baseline={baselineCalls} candidate={candidateCalls} />
      </section>

      <section className={shared.section} aria-labelledby="steps-heading">
        <div className={shared.sectionHead}>
          <div className={shared.sectionTitleGroup}>
            <h2 id="steps-heading" className={shared.sectionTitle}>
              Replay steps
            </h2>
            <span className={shared.sectionMeta}>
              {pluralize(baselineItem?.steps.length ?? 0, "baseline step")} vs{" "}
              {pluralize(candidateItem?.steps.length ?? 0, "candidate step")}
            </span>
          </div>
        </div>
        <div className={styles.stepGrid}>
          <StepColumn title="Baseline" steps={baselineItem?.steps ?? []} />
          <StepColumn title="Candidate" steps={candidateItem?.steps ?? []} />
        </div>
      </section>
    </div>
  );
}

export default function ComparePage() {
  const navigate = useNavigate();
  const { runId = "", scenarioId = "" } = useParams<{ runId: string; scenarioId: string }>();

  const query = useQuery({
    queryKey: ["run-scenario-comparison", runId, scenarioId],
    queryFn: ({ signal }) => getRunScenarioComparison(runId, scenarioId, signal),
    enabled: runId.length > 0 && scenarioId.length > 0,
  });

  if (query.isPending) {
    return <CompareSkeleton />;
  }

  if (query.isError || query.data === undefined) {
    const error = query.error;
    const isNotFound = error instanceof ApiError && error.status === 404;
    const authFailed = error instanceof ApiError && error.status === 401;
    const title = isNotFound
      ? "Comparison not found"
      : authFailed
        ? "Session expired"
        : "Couldn't load this comparison";
    const detail = isNotFound
      ? (error instanceof ApiError ? error.detail : "This comparison does not exist.") ||
        "This run does not exist in the connected project, or it has no comparison for this scenario."
      : error instanceof ApiError
        ? error.detail
        : "Something went wrong while loading the comparison. Retry in a moment.";
    return (
      <div className={shared.page}>
        <div className={styles.crumbs}>
          <Link to="/runs" className={shared.backLink}>
            Runs
          </Link>
        </div>
        <div className={shared.statePanel} role="alert">
          <h1 className={shared.stateTitle}>{title}</h1>
          <p className={shared.stateCopy}>{detail}</p>
          {error instanceof ApiError && error.requestId ? (
            <p className={shared.errorDetail}>Request {error.requestId}</p>
          ) : null}
          <div className={shared.stateActions}>
            {isNotFound ? (
              <Button size="sm" onClick={() => navigate("/runs")}>
                Back to runs
              </Button>
            ) : (
              <Button size="sm" loading={query.isFetching} onClick={() => void query.refetch()}>
                Retry
              </Button>
            )}
          </div>
        </div>
      </div>
    );
  }

  return (
    <CompareView
      key={`${runId}-${scenarioId}`}
      comparison={query.data}
      isFetching={query.isFetching}
      onRefresh={() => void query.refetch()}
    />
  );
}
