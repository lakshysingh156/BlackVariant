import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { listRuns } from "../api/runs";
import { listTrends } from "../api/trends";
import { TrendSparkline } from "../components/TrendSparkline";
import { VerdictBadge } from "../components/VerdictBadge";
import { VerdictDistributionBar } from "../components/VerdictDistributionBar";
import { Badge, Button, Kbd, TerminalIcon, type BadgeTone } from "../design";
import { useAuth } from "../lib/auth";
import { cx } from "../lib/cx";
import { formatTimestampParts, pluralize } from "../lib/format";
import shared from "../styles/console.module.css";
import styles from "./OverviewPage.module.css";

type CliTab = "compare" | "ci" | "init" | "benchmark";

const CLI_SNIPPETS: Record<CliTab, { label: string; command: string }> = {
  compare: {
    label: "Compare",
    command:
      "uv run bv compare src/blackvariant/examples/refund_scenario.yaml --baseline-agent blackvariant.examples.refund_agent:replay_entrypoint --candidate-agent blackvariant.examples.refund_agent:replay_entrypoint --baseline-fakes blackvariant.examples.refund_fakes:make_fake_world --candidate-fakes blackvariant.examples.refund_fakes:make_fake_world --repeats 5",
  },
  ci: {
    label: "CI gate",
    command:
      "uv run bv ci scenarios/ --baseline-agent pkg:baseline --candidate-agent pkg:candidate --markdown report.md --junit junit.xml",
  },
  init: {
    label: "Initialize",
    command: "uv run bv init",
  },
  benchmark: {
    label: "Benchmark",
    command: "uv run bv benchmark",
  },
};

function QueryError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className={styles.queryError} role="alert">
      <p>{message}</p>
      <Button size="sm" variant="secondary" onClick={onRetry}>
        Retry
      </Button>
    </div>
  );
}

export default function OverviewPage() {
  const { activeProject, canWrite } = useAuth();
  const [cliTab, setCliTab] = useState<CliTab>("compare");
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState(false);

  const runsQuery = useQuery({
    queryKey: ["overview-runs", activeProject?.project_id],
    queryFn: ({ signal }) => listRuns({ limit: 5, order: "newest" }, signal),
  });

  const trendsQuery = useQuery({
    queryKey: ["overview-trends", activeProject?.project_id],
    queryFn: ({ signal }) => listTrends({ limit: 5 }, signal),
  });

  const runs = runsQuery.data?.items ?? [];
  const trends = trendsQuery.data?.items ?? [];
  const totalRegressions = runs.reduce((total, run) => total + run.regression_count, 0);
  const totalFlaky = runs.reduce((total, run) => total + run.flaky_count, 0);
  const totalPasses = runs.reduce((total, run) => total + run.pass_count, 0);
  const totalImprovements = runs.reduce((total, run) => total + run.improved_count, 0);
  const scenarioExecutions = runs.reduce((total, run) => total + run.scenario_count, 0);
  const latestRun = runs[0];
  const hasReleaseBlock = totalRegressions > 0;
  const signalTone: BadgeTone = runsQuery.isError
    ? "warning"
    : runsQuery.isPending || runs.length === 0
      ? "neutral"
      : hasReleaseBlock
        ? "danger"
        : "success";
  const signalLabel = runsQuery.isError
    ? "Signal unavailable"
    : runsQuery.isPending
      ? "Loading recent signal"
      : runs.length === 0
        ? "Awaiting first replay"
        : hasReleaseBlock
          ? "Regression detected"
          : "No regressions in recent runs";

  async function handleCopyCommand() {
    setCopied(false);
    setCopyError(false);
    if (!navigator.clipboard) {
      setCopyError(true);
      return;
    }
    await navigator.clipboard.writeText(CLI_SNIPPETS[cliTab].command).then(
      () => {
        setCopied(true);
        window.setTimeout(() => setCopied(false), 1500);
      },
      () => setCopyError(true),
    );
  }

  return (
    <div className={shared.page}>
      <header className={styles.pageHeader}>
        <div className={styles.titleGroup}>
          <p className={styles.eyebrow}>Workspace / Overview</p>
          <h1 className={styles.title}>Release confidence</h1>
          <p className={styles.subtitle}>
            A live read on replay outcomes for {activeProject?.name ?? "your project"}.
          </p>
        </div>
        <div className={styles.headerActions}>
          <Link to="/runs" className={styles.headerLink}>
            Explore runs
          </Link>
          {canWrite ? (
            <Link to="/scenarios/new" className={cx(styles.headerLink, styles.headerLinkPrimary)}>
              Create scenario
            </Link>
          ) : (
            <Link to="/scenarios" className={cx(styles.headerLink, styles.headerLinkPrimary)}>
              Browse scenarios
            </Link>
          )}
        </div>
      </header>

      <section className={styles.signalPanel} aria-labelledby="release-signal-title">
        <div className={styles.signalCopy}>
          <div className={styles.signalTopline}>
            <p className={styles.signalEyebrow}>Release signal</p>
            <Badge tone={signalTone} dot>
              {signalLabel}
            </Badge>
          </div>
          <h2 id="release-signal-title" className={styles.signalTitle}>
            {runsQuery.isError
              ? "Recent outcomes could not be loaded."
              : runsQuery.isPending
                ? "Gathering the latest replay outcomes."
                : runs.length === 0
                  ? "Your first replay starts here."
                  : hasReleaseBlock
                    ? `${totalRegressions} regression ${totalRegressions === 1 ? "verdict needs" : "verdicts need"} review.`
                    : "Recent runs have no release-blocking regressions."}
          </h2>
          <p className={styles.signalDescription}>
            {runsQuery.isError
              ? "Retry the runs request to refresh this project's release signal."
              : runs.length === 0 && !runsQuery.isPending
                ? "Run a comparison locally or in CI. Blackvariant stores the evidence and keeps your agent code in your environment."
                : "This signal is calculated from the five most recent run uploads. Open a run to inspect its scenario-level evidence."}
          </p>
          <div className={styles.signalMeta}>
            {latestRun ? (
              <>
                <span>Latest run</span>
                <Link to={`/runs/${latestRun.id}`} className={styles.latestRunLink}>
                  {latestRun.name}
                </Link>
                <span aria-hidden="true">·</span>
                <time dateTime={latestRun.created_at}>
                  {formatTimestampParts(latestRun.created_at).date}
                </time>
              </>
            ) : (
              <span>Project data stays private to signed-in members.</span>
            )}
          </div>
        </div>
        <div className={styles.signalBreakdown}>
          <div className={styles.breakdownHead}>
            <span>Latest {runs.length > 0 ? runs.length : 5} runs</span>
            <Kbd>5 max</Kbd>
          </div>
          <VerdictDistributionBar
            pass={totalPasses}
            regression={totalRegressions}
            flaky={totalFlaky}
            improved={totalImprovements}
            width={280}
            height={8}
          />
          <div className={styles.breakdownLegend}>
            <span>
              <i className={styles.legendPass} aria-hidden="true" />
              {totalPasses} pass
            </span>
            <span>
              <i className={styles.legendRegression} aria-hidden="true" />
              {totalRegressions} regression
            </span>
            <span>
              <i className={styles.legendFlaky} aria-hidden="true" />
              {totalFlaky} flaky
            </span>
            <span>
              <i className={styles.legendImproved} aria-hidden="true" />
              {totalImprovements} improved
            </span>
          </div>
        </div>
      </section>

      <div
        className={cx(shared.statGrid, styles.metricStrip)}
        role="group"
        aria-label="Recent replay metrics"
      >
        <div className={shared.statCard}>
          <span className={shared.statLabel}>Runs analyzed</span>
          <span className={cx(shared.statValue, styles.metricValue)}>
            {runsQuery.isSuccess ? runs.length : "-"}
          </span>
          <span className={shared.statHint}>Most recent uploads · max 5</span>
        </div>
        <div className={shared.statCard}>
          <span className={shared.statLabel}>Scenario executions</span>
          <span className={cx(shared.statValue, styles.metricValue)}>
            {runsQuery.isSuccess ? scenarioExecutions : "-"}
          </span>
          <span className={shared.statHint}>Across the analyzed runs</span>
        </div>
        <div className={shared.statCard}>
          <span className={shared.statLabel}>Regression verdicts</span>
          <span
            className={cx(
              shared.statValue,
              styles.metricValue,
              totalRegressions > 0 && shared.countDanger,
            )}
          >
            {runsQuery.isSuccess ? totalRegressions : "-"}
          </span>
          <span className={shared.statHint}>Require release review</span>
        </div>
        <div className={shared.statCard}>
          <span className={shared.statLabel}>Flaky verdicts</span>
          <span
            className={cx(
              shared.statValue,
              styles.metricValue,
              totalFlaky > 0 && shared.countWarning,
            )}
          >
            {runsQuery.isSuccess ? totalFlaky : "-"}
          </span>
          <span className={shared.statHint}>Separated from regressions</span>
        </div>
      </div>

      <section className={styles.splitGrid} aria-label="Recent project activity">
        <div className={styles.panel}>
          <div className={styles.panelHead}>
            <div>
              <h2 className={styles.panelTitle}>Latest runs</h2>
              <p className={styles.panelSubtitle}>Newest replay uploads in this project</p>
            </div>
            <Link to="/runs" className={styles.panelLink}>
              All runs <span aria-hidden="true">→</span>
            </Link>
          </div>
          {runsQuery.isPending ? (
            <p className={styles.emptyRow} role="status">
              Loading recent runs…
            </p>
          ) : runsQuery.isError ? (
            <QueryError
              message="Runs could not be loaded. Your project data has not been changed."
              onRetry={() => void runsQuery.refetch()}
            />
          ) : runs.length === 0 ? (
            <div className={styles.emptyState}>
              <p>No replay runs yet</p>
              <span>Upload your first comparison to establish a release baseline.</span>
              <Link to="/scenarios">
                Review scenarios <span aria-hidden="true">→</span>
              </Link>
            </div>
          ) : (
            <div className={styles.list}>
              {runs.map((run) => {
                const timestamp = formatTimestampParts(run.created_at);
                return (
                  <Link key={run.id} to={`/runs/${run.id}`} className={styles.listRow}>
                    <span className={styles.runMark} aria-hidden="true" />
                    <span className={styles.listRowMain}>
                      <span className={styles.listRowTitle}>{run.name}</span>
                      <span className={styles.listRowMeta}>
                        {run.candidate.name} · {pluralize(run.scenario_count, "scenario")} ·{" "}
                        {timestamp.date}
                      </span>
                    </span>
                    <span className={styles.listRowRight}>
                      <VerdictDistributionBar
                        pass={run.pass_count}
                        regression={run.regression_count}
                        flaky={run.flaky_count}
                        improved={run.improved_count}
                      />
                      <VerdictBadge verdict={run.verdict} />
                    </span>
                  </Link>
                );
              })}
            </div>
          )}
        </div>

        <div className={styles.panel}>
          <div className={styles.panelHead}>
            <div>
              <h2 className={styles.panelTitle}>Scenario health</h2>
              <p className={styles.panelSubtitle}>Latest verdict and recent trend per scenario</p>
            </div>
            <Link to="/trends" className={styles.panelLink}>
              All trends <span aria-hidden="true">→</span>
            </Link>
          </div>
          {trendsQuery.isPending ? (
            <p className={styles.emptyRow} role="status">
              Loading scenario health…
            </p>
          ) : trendsQuery.isError ? (
            <QueryError
              message="Scenario trends could not be loaded. Retry to refresh this view."
              onRetry={() => void trendsQuery.refetch()}
            />
          ) : trends.length === 0 ? (
            <div className={styles.emptyState}>
              <p>No scenario history yet</p>
              <span>Scenario health appears after a run includes saved scenarios.</span>
              <Link to="/trends">
                Explore trends <span aria-hidden="true">→</span>
              </Link>
            </div>
          ) : (
            <div className={styles.list}>
              {trends.map((item) => (
                <Link
                  key={item.scenario.id}
                  to={`/scenarios/${item.scenario.id}/trends`}
                  className={styles.listRow}
                >
                  <span className={styles.listRowMain}>
                    <span className={styles.listRowTitle}>{item.scenario.name}</span>
                    <span className={styles.listRowMeta}>
                      {pluralize(item.total, "verdict")} · {item.totals.regression_count} reg ·{" "}
                      {item.totals.flaky_count} flaky
                    </span>
                  </span>
                  <span className={styles.listRowRight}>
                    <TrendSparkline points={item.recent} />
                    <VerdictBadge verdict={item.latest.verdict} />
                  </span>
                </Link>
              ))}
            </div>
          )}
        </div>
      </section>

      <section className={styles.cliCard} aria-label="CLI quickstart">
        <div className={styles.cliHead}>
          <div className={styles.cliTitleGroup}>
            <span className={styles.cliIcon} aria-hidden="true">
              <TerminalIcon width={15} height={15} />
            </span>
            <div>
              <h2 className={styles.panelTitle}>Bring your next run in</h2>
              <p className={styles.panelSubtitle}>
                Replays execute in your process; Blackvariant stores the evidence.
              </p>
            </div>
          </div>
          <div className={shared.filterGroup} role="group" aria-label="CLI command presets">
            {(Object.keys(CLI_SNIPPETS) as CliTab[]).map((tab) => (
              <button
                key={tab}
                type="button"
                className={shared.filterButton}
                aria-pressed={cliTab === tab}
                onClick={() => {
                  setCliTab(tab);
                  setCopied(false);
                  setCopyError(false);
                }}
              >
                {CLI_SNIPPETS[tab].label}
              </button>
            ))}
          </div>
        </div>
        <div className={styles.cliCodeRow}>
          <pre className={styles.cliCommand}>
            <span aria-hidden="true">$ </span>
            {CLI_SNIPPETS[cliTab].command}
          </pre>
          <Button size="sm" variant="secondary" onClick={() => void handleCopyCommand()}>
            {copied ? "Copied" : "Copy command"}
          </Button>
        </div>
        {copyError ? (
          <p className={styles.copyError} role="status">
            Clipboard access is unavailable. Select the command above to copy it.
          </p>
        ) : null}
      </section>
    </div>
  );
}
