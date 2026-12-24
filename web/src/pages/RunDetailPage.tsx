import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { ApiError } from "../api/client";
import { exportRunCsv, getRun } from "../api/runs";
import type { RunDetail, VerdictFilter } from "../api/types";
import { VerdictBadge } from "../components/VerdictBadge";
import { Button, Table, TBody, Td, Th, THead, Tr } from "../design";
import { useAuth, useRequiredApiKey } from "../lib/auth";
import { cx } from "../lib/cx";
import {
  formatNoiseMargin,
  formatPercent,
  formatScore,
  formatTimestamp,
  shortId,
} from "../lib/format";
import { VERDICT_LABELS, VERDICT_ORDER } from "../lib/verdict";
import shared from "../styles/console.module.css";
import styles from "./RunDetailPage.module.css";

const FILTERS: readonly { id: VerdictFilter; label: string }[] = [
  { id: "all", label: "All" },
  ...VERDICT_ORDER.map((verdict) => ({ id: verdict, label: VERDICT_LABELS[verdict] })),
];

function releaseNote(run: RunDetail): string {
  if (run.verdict === "regression") {
    return "Blocks release: one or more scenarios regressed against the baseline.";
  }
  if (run.verdict === "flaky") {
    return "No release block: flaky scenarios are quarantined until the baseline is stable.";
  }
  if (run.verdict === "improved") {
    return "No release block: the candidate improved on a flaky baseline.";
  }
  return "No regressions detected. Safe to release.";
}

function countStatClass(count: number, tone: "danger" | "warning" | "accent"): string {
  if (count === 0) return cx(styles.statValue);
  if (tone === "danger") return cx(styles.statValue, styles.statDanger);
  if (tone === "warning") return cx(styles.statValue, styles.statWarning);
  return cx(styles.statValue, styles.statAccent);
}

function DetailSkeleton() {
  return (
    <div className={styles.detailSkeleton} role="status" aria-busy="true">
      <span className="bv-visually-hidden">Loading run</span>
      <div className={styles.skeletonStrip} aria-hidden="true">
        {[0, 1, 2, 3, 4, 5].map((item) => (
          <span key={item} className={shared.skeletonBar} style={{ flex: 0.5, minWidth: 40 }} />
        ))}
      </div>
      <div className={shared.skeleton} aria-hidden="true">
        {[0, 1, 2, 3, 4].map((row) => (
          <div key={row} className={shared.skeletonRow}>
            <span className={shared.skeletonBar} style={{ flex: 2.4 }} />
            <span className={shared.skeletonBar} style={{ flex: 1.1 }} />
            <span className={shared.skeletonBar} style={{ flex: 1 }} />
            <span className={shared.skeletonBar} style={{ flex: 1 }} />
            <span className={shared.skeletonBar} style={{ flex: 3 }} />
          </div>
        ))}
      </div>
    </div>
  );
}

export default function RunDetailPage() {
  const apiKey = useRequiredApiKey();
  const { disconnect } = useAuth();
  const navigate = useNavigate();
  const { runId = "" } = useParams<{ runId: string }>();
  const [filter, setFilter] = useState<VerdictFilter>("all");
  const [exporting, setExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  const query = useQuery({
    queryKey: ["run", runId],
    queryFn: ({ signal }) => getRun(apiKey, runId, signal),
    enabled: runId.length > 0,
  });

  async function handleExport(runIdForExport: string) {
    setExporting(true);
    setExportError(null);
    try {
      const csv = await exportRunCsv(apiKey, runIdForExport);
      const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
      try {
        const anchor = document.createElement("a");
        anchor.href = url;
        anchor.download = `blackvariant-run-${runIdForExport}.csv`;
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
      } finally {
        URL.revokeObjectURL(url);
      }
    } catch (error) {
      setExportError(
        error instanceof ApiError
          ? error.detail
          : "Couldn't export this run. Check that the API is reachable and retry.",
      );
    } finally {
      setExporting(false);
    }
  }

  if (query.isPending) {
    return (
      <div className={shared.page}>
        <DetailSkeleton />
      </div>
    );
  }

  if (query.isError || query.data === undefined) {
    const error = query.error;
    const isNotFound = error instanceof ApiError && error.status === 404;
    const authFailed = error instanceof ApiError && error.status === 401;
    const title = isNotFound
      ? "Run not found"
      : authFailed
        ? "API key rejected"
        : "Couldn't load this run";
    const detail = isNotFound
      ? "This run does not exist in the connected project, or the id is wrong."
      : error instanceof ApiError
        ? error.detail
        : "Something went wrong while loading the run. Retry in a moment.";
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
            {authFailed ? (
              <Button size="sm" variant="secondary" onClick={disconnect}>
                Change API key
              </Button>
            ) : null}
          </div>
        </div>
      </div>
    );
  }

  const run = query.data;
  const verdicts =
    filter === "all" ? run.verdicts : run.verdicts.filter((item) => item.verdict === filter);

  return (
    <div className={shared.page}>
      <div className={styles.crumbs}>
        <Link to="/runs" className={shared.backLink}>
          Runs
        </Link>
        <span aria-hidden="true">/</span>
        <span className={`bv-mono ${styles.crumbId}`} title={run.id}>
          {shortId(run.id)}
        </span>
      </div>

      <header className={shared.pageHeader}>
        <div className={shared.titleGroup}>
          <div className={shared.titleRow}>
            <h1 className={shared.title}>{run.name}</h1>
            <VerdictBadge verdict={run.verdict} />
          </div>
          <p className={shared.subtitle}>
            {run.candidate.name} · created {formatTimestamp(run.created_at)}
          </p>
          {run.candidate.description ? (
            <p className={styles.candidateDescription}>{run.candidate.description}</p>
          ) : null}
        </div>
        <div className={shared.headerActions}>
          <Button
            size="sm"
            variant="secondary"
            loading={exporting}
            onClick={() => void handleExport(run.id)}
          >
            Export CSV
          </Button>
          <Button
            size="sm"
            variant="secondary"
            loading={query.isFetching}
            onClick={() => void query.refetch()}
          >
            Refresh
          </Button>
        </div>
      </header>
      {exportError ? (
        <p role="alert" className={styles.exportError}>
          {exportError}
        </p>
      ) : null}

      <section aria-label="Run summary">
        <div className={styles.summaryStrip}>
          <div className={styles.stat}>
            <span className={styles.statLabel}>Scenarios</span>
            <span className={styles.statValue}>{run.scenario_count}</span>
          </div>
          <div className={styles.stat}>
            <span className={styles.statLabel}>Repeats</span>
            <span className={styles.statValue}>{run.repeats}</span>
          </div>
          <div className={styles.stat}>
            <span className={styles.statLabel}>Pass</span>
            <span className={styles.statValue}>{run.pass_count}</span>
          </div>
          <div className={styles.stat}>
            <span className={styles.statLabel}>Regression</span>
            <span className={countStatClass(run.regression_count, "danger")}>
              {run.regression_count}
            </span>
          </div>
          <div className={styles.stat}>
            <span className={styles.statLabel}>Flaky</span>
            <span className={countStatClass(run.flaky_count, "warning")}>{run.flaky_count}</span>
          </div>
          <div className={styles.stat}>
            <span className={styles.statLabel}>Improved</span>
            <span className={countStatClass(run.improved_count, "accent")}>
              {run.improved_count}
            </span>
          </div>
        </div>
        <p className={styles.releaseNote}>{releaseNote(run)}</p>
      </section>

      <section className={shared.section} aria-labelledby="verdicts-heading">
        <div className={shared.sectionHead}>
          <div className={shared.sectionTitleGroup}>
            <h2 id="verdicts-heading" className={shared.sectionTitle}>
              Verdicts
            </h2>
            <span className={shared.sectionMeta}>
              {verdicts.length} of {run.verdicts.length} scenarios
            </span>
          </div>
          <div className={shared.filterGroup} role="group" aria-label="Filter verdicts by result">
            {FILTERS.map((option) => (
              <button
                key={option.id}
                type="button"
                className={shared.filterButton}
                aria-pressed={filter === option.id}
                onClick={() => setFilter(option.id)}
              >
                {option.label}
              </button>
            ))}
          </div>
        </div>

        {verdicts.length === 0 ? (
          <div className={shared.statePanel}>
            <h3 className={shared.stateTitle}>
              No {filter === "all" ? "" : `${VERDICT_LABELS[filter].toLowerCase()} `}verdicts
            </h3>
            <p className={shared.stateCopy}>
              This run has no scenarios with that verdict. Show all verdicts to review the run.
            </p>
            <div className={shared.stateActions}>
              <Button size="sm" onClick={() => setFilter("all")}>
                Show all verdicts
              </Button>
            </div>
          </div>
        ) : (
          <Table label="Verdicts">
            <THead>
              <Tr>
                <Th>Scenario</Th>
                <Th>Verdict</Th>
                <Th align="right">Baseline</Th>
                <Th align="right">Candidate</Th>
                <Th align="right">Flakiness</Th>
                <Th>Reason</Th>
                <Th>Evidence</Th>
              </Tr>
            </THead>
            <TBody>
              {verdicts.map((item) => (
                <Tr key={item.id}>
                  <Td>
                    <div className={shared.cellStack}>
                      <span className={styles.scenarioName}>{item.scenario_name}</span>
                      <span className={shared.cellSecondary}>
                        {shortId(item.scenario_id)} · v{item.scenario_version}
                      </span>
                    </div>
                  </Td>
                  <Td>
                    <VerdictBadge verdict={item.verdict} />
                  </Td>
                  <Td align="right" numeric>
                    <div className={shared.numericStack}>
                      <span>
                        {item.baseline_passed}/{item.repeats}
                      </span>
                      <span className={cx(shared.cellSecondary, styles.nowrap)}>
                        {formatPercent(item.baseline_pass_rate)}
                      </span>
                    </div>
                  </Td>
                  <Td align="right" numeric>
                    <div className={shared.numericStack}>
                      <span>
                        {item.candidate_passed}/{item.repeats}
                      </span>
                      <span className={cx(shared.cellSecondary, styles.nowrap)}>
                        {formatPercent(item.candidate_pass_rate)}
                      </span>
                    </div>
                  </Td>
                  <Td align="right" numeric>
                    <div className={shared.numericStack}>
                      <span>{formatScore(item.flakiness_score)}</span>
                      <span className={cx(shared.cellSecondary, styles.nowrap)}>
                        {formatNoiseMargin(item.noise_margin)}
                      </span>
                    </div>
                  </Td>
                  <Td>
                    <div className={styles.reasonText}>{item.reason}</div>
                  </Td>
                  <Td>
                    <Link
                      to={`/runs/${run.id}/scenarios/${item.scenario_id}`}
                      className={styles.scenarioLink}
                    >
                      Compare
                    </Link>
                  </Td>
                </Tr>
              ))}
            </TBody>
          </Table>
        )}
      </section>
    </div>
  );
}
