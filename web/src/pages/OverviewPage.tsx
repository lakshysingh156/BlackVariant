import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { listRuns } from "../api/runs";
import { listTrends } from "../api/trends";
import { TrendSparkline } from "../components/TrendSparkline";
import { VerdictBadge } from "../components/VerdictBadge";
import { VerdictDistributionBar } from "../components/VerdictDistributionBar";
import { Badge, Button, Kbd, ShieldIcon, TerminalIcon } from "../design";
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
    label: "CI Gate",
    command:
      "uv run bv ci scenarios/ --baseline-agent pkg:baseline --candidate-agent pkg:candidate --markdown report.md --junit junit.xml",
  },
  init: {
    label: "Init",
    command: "uv run bv init",
  },
  benchmark: {
    label: "Benchmark",
    command: "uv run bv benchmark",
  },
};

const MATRIX_ROWS = [
  { label: "refund_ord_1001", states: ["pass", "pass", "pass", "regression", "pass"] },
  { label: "refund_duplicate", states: ["pass", "pass", "pass", "pass", "pass"] },
  { label: "calendar_dr_rao", states: ["pass", "flaky", "pass", "pass", "pass"] },
  { label: "calendar_no_slots", states: ["pass", "pass", "regression", "pass", "pass"] },
  { label: "tool_guard_write", states: ["pass", "pass", "pass", "pass", "pass"] },
] as const;

function TraceMatrixGraphic() {
  return (
    <div className={styles.heroVisual}>
      <div className={styles.matrixHeader}>
        <span className={styles.matrixTitle}>Deterministic Replay Matrix</span>
        <Badge tone="success" dot>
          0 live side effects
        </Badge>
      </div>
      <svg
        className={styles.matrixSvg}
        viewBox="0 0 320 124"
        role="img"
        aria-label="Deterministic replay matrix showing baseline and candidate repeat verdicts across scenarios"
      >
        {MATRIX_ROWS.map((row, rowIdx) => {
          const y = 14 + rowIdx * 22;
          return (
            <g key={row.label}>
              <text
                x="2"
                y={y + 4}
                fill="var(--bv-subtle)"
                fontSize="9"
                fontFamily="var(--bv-font-mono)"
              >
                {row.label}
              </text>
              <line x1="126" y1={y} x2="306" y2={y} stroke="var(--bv-border)" strokeWidth="1" />
              {row.states.map((state, colIdx) => {
                const cxPos = 138 + colIdx * 40;
                const fill =
                  state === "regression"
                    ? "var(--bv-danger)"
                    : state === "flaky"
                      ? "var(--bv-warning)"
                      : "var(--bv-success)";
                return (
                  <g key={`${row.label}-${colIdx}`}>
                    <circle
                      cx={cxPos}
                      cy={y}
                      r="6.5"
                      fill="var(--bv-surface)"
                      stroke="var(--bv-border-strong)"
                      strokeWidth="1"
                    />
                    <circle cx={cxPos} cy={y} r="3" fill={fill} />
                  </g>
                );
              })}
            </g>
          );
        })}
      </svg>
      <div className={styles.matrixLegend}>
        <span className={styles.legendItems}>
          <span className={styles.legendItem}>
            <span className={styles.dotPass} /> pass
          </span>
          <span className={styles.legendItem}>
            <span className={styles.dotRegression} /> regression
          </span>
          <span className={styles.legendItem}>
            <span className={styles.dotFlaky} /> flaky
          </span>
        </span>
        <span>240/240 benchmark</span>
      </div>
    </div>
  );
}

export default function OverviewPage() {
  const { activeProject, canWrite } = useAuth();
  const [cliTab, setCliTab] = useState<CliTab>("compare");
  const [copied, setCopied] = useState(false);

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

  const totalRegressions = runs.reduce((acc, run) => acc + run.regression_count, 0);
  const totalFlaky = runs.reduce((acc, run) => acc + run.flaky_count, 0);

  function handleCopyCommand() {
    const cmd = CLI_SNIPPETS[cliTab].command;
    if (navigator.clipboard) {
      void navigator.clipboard.writeText(cmd);
    }
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  }

  return (
    <div className={shared.page}>
      <section className={styles.hero} aria-label="Blackvariant mission control">
        <div className={styles.heroBody}>
          <div className={styles.heroEyebrowRow}>
            <Badge tone="accent" mono>
              v0.1 · DETERMINISTIC REPLAY
            </Badge>
            <Badge tone="neutral" mono>
              <ShieldIcon width={12} height={12} /> Fake-tool sandbox
            </Badge>
          </div>
          <h1 className={styles.heroHeadline}>
            Know what your agent will break{" "}
            <span className={styles.heroHeadlineMuted}>before you ship the change.</span>
          </h1>
          <p className={styles.heroCopy}>
            Replay real traces against prompt, model or tool changes with stateful fake worlds.
            Repeat each scenario to separate real regressions from noise, and gate pull requests
            with zero live side effects.
          </p>
          <div className={styles.heroActions}>
            <Link to="/runs">
              <Button variant="primary" size="md">
                Inspect runs
              </Button>
            </Link>
            {canWrite ? (
              <Link to="/scenarios/new">
                <Button variant="secondary" size="md">
                  New scenario
                </Button>
              </Link>
            ) : (
              <Link to="/scenarios">
                <Button variant="secondary" size="md">
                  Browse scenarios
                </Button>
              </Link>
            )}
            <Kbd>Ctrl K</Kbd>
          </div>
        </div>
        <TraceMatrixGraphic />
      </section>

      <div className={shared.statGrid} role="group" aria-label="Workspace telemetry">
        <div className={shared.statCard}>
          <span className={shared.statLabel}>Recent runs</span>
          <span className={shared.statValue}>{runs.length}</span>
          <span className={shared.statHint}>Latest replay uploads</span>
        </div>
        <div className={shared.statCard}>
          <span className={shared.statLabel}>Tracked scenarios</span>
          <span className={shared.statValue}>{trends.length}</span>
          <span className={shared.statHint}>With verdict history</span>
        </div>
        <div className={shared.statCard}>
          <span className={shared.statLabel}>Regressions</span>
          <span
            className={
              totalRegressions > 0 ? cx(shared.statValue, shared.countDanger) : shared.statValue
            }
          >
            {totalRegressions}
          </span>
          <span className={shared.statHint}>Blocking release candidates</span>
        </div>
        <div className={shared.statCard}>
          <span className={shared.statLabel}>Flaky quarantined</span>
          <span
            className={
              totalFlaky > 0 ? cx(shared.statValue, shared.countWarning) : shared.statValue
            }
          >
            {totalFlaky}
          </span>
          <span className={shared.statHint}>Non-blocking noise</span>
        </div>
      </div>

      <section className={styles.splitGrid} aria-label="Recent activity">
        <div className={styles.panel}>
          <div className={styles.panelHead}>
            <h2 className={styles.panelTitle}>Latest runs</h2>
            <Link to="/runs" className={styles.panelLink}>
              View all runs →
            </Link>
          </div>
          {runs.length === 0 ? (
            <p className={styles.emptyRow}>
              No runs uploaded yet. Run `bv compare` or `bv ci` to upload your first run.
            </p>
          ) : (
            <div className={styles.list}>
              {runs.map((run) => {
                const ts = formatTimestampParts(run.created_at);
                return (
                  <Link key={run.id} to={`/runs/${run.id}`} className={styles.listRow}>
                    <div className={styles.listRowMain}>
                      <span className={styles.listRowTitle}>{run.name}</span>
                      <span className={styles.listRowMeta}>
                        {run.candidate.name} · {pluralize(run.scenario_count, "scenario")} ·{" "}
                        {ts.date}
                      </span>
                    </div>
                    <div className={styles.listRowRight}>
                      <VerdictDistributionBar
                        pass={run.pass_count}
                        regression={run.regression_count}
                        flaky={run.flaky_count}
                        improved={run.improved_count}
                      />
                      <VerdictBadge verdict={run.verdict} />
                    </div>
                  </Link>
                );
              })}
            </div>
          )}
        </div>

        <div className={styles.panel}>
          <div className={styles.panelHead}>
            <h2 className={styles.panelTitle}>Scenario health</h2>
            <Link to="/trends" className={styles.panelLink}>
              View all trends →
            </Link>
          </div>
          {trends.length === 0 ? (
            <p className={styles.emptyRow}>
              No scenario trends recorded yet. Trends populate automatically after your first run.
            </p>
          ) : (
            <div className={styles.list}>
              {trends.map((item) => (
                <Link
                  key={item.scenario.id}
                  to={`/scenarios/${item.scenario.id}/trends`}
                  className={styles.listRow}
                >
                  <div className={styles.listRowMain}>
                    <span className={styles.listRowTitle}>{item.scenario.name}</span>
                    <span className={styles.listRowMeta}>
                      {pluralize(item.total, "verdict")} · {item.totals.regression_count} reg ·{" "}
                      {item.totals.flaky_count} flaky
                    </span>
                  </div>
                  <div className={styles.listRowRight}>
                    <TrendSparkline points={item.recent} />
                    <VerdictBadge verdict={item.latest.verdict} />
                  </div>
                </Link>
              ))}
            </div>
          )}
        </div>
      </section>

      <section className={styles.cliCard} aria-label="CLI quickstart">
        <div className={styles.cliHead}>
          <div className={styles.heroEyebrowRow}>
            <TerminalIcon width={15} height={15} />
            <h2 className={styles.panelTitle}>CLI Quickstart</h2>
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
                }}
              >
                {CLI_SNIPPETS[tab].label}
              </button>
            ))}
          </div>
        </div>
        <div className={styles.cliCodeRow}>
          <pre className={styles.cliCommand}>$ {CLI_SNIPPETS[cliTab].command}</pre>
          <Button size="sm" variant="secondary" onClick={handleCopyCommand}>
            {copied ? "Copied" : "Copy"}
          </Button>
        </div>
      </section>
    </div>
  );
}
