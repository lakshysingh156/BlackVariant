import { useInfiniteQuery } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";

import { ApiError } from "../api/client";
import { getScenarioTrends } from "../api/trends";
import { VerdictBadge } from "../components/VerdictBadge";
import { VerdictStrip } from "../components/VerdictStrip";
import { Badge, Button, Table, TBody, Td, Th, THead, Tr } from "../design";
import { useAuth, useRequiredApiKey } from "../lib/auth";
import { cx } from "../lib/cx";
import {
  formatNoiseMargin,
  formatPercent,
  formatScore,
  formatTimestampParts,
  pluralize,
  shortId,
} from "../lib/format";
import { VERDICT_LABELS } from "../lib/verdict";
import shared from "../styles/console.module.css";
import styles from "./ScenarioTrendsPage.module.css";

const PAGE_SIZE = 25;
const STRIP_LIMIT = 20;

function errorTitle(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return "API key rejected";
    if (error.status === 404) return "Scenario not found";
    if (error.status === 0) return "API unreachable";
  }
  return "Couldn't load scenario trends";
}

function errorDetail(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 404) {
      return "This scenario does not exist in this project. It may belong to another project or the link is out of date.";
    }
    return error.detail;
  }
  return "Something went wrong while loading this scenario's verdict history. Retry in a moment.";
}

export default function ScenarioTrendsPage() {
  const { scenarioId = "" } = useParams<{ scenarioId: string }>();
  const apiKey = useRequiredApiKey();
  const { disconnect } = useAuth();
  const navigate = useNavigate();

  const query = useInfiniteQuery({
    queryKey: ["scenario-trends", scenarioId],
    queryFn: ({ pageParam, signal }) =>
      getScenarioTrends(apiKey, scenarioId, { limit: PAGE_SIZE, cursor: pageParam }, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
    enabled: scenarioId.length > 0,
  });

  const firstPage = query.data?.pages[0];
  const items = query.data?.pages.flatMap((page) => page.items) ?? [];
  const error = query.error;
  const authFailed = error instanceof ApiError && error.status === 401;
  const notFound = error instanceof ApiError && error.status === 404;

  if (query.isPending) {
    return (
      <div className={shared.page}>
        <div className={shared.titleGroup}>
          <h1 className={shared.title}>Scenario trends</h1>
          <p className={shared.subtitle}>Loading verdict history.</p>
        </div>
        <section className={shared.section} aria-label="Scenario verdict history">
          <div role="status" aria-busy="true" className={shared.skeleton}>
            <span className="bv-visually-hidden">Loading scenario trends</span>
            {[0, 1, 2, 3, 4, 5].map((row) => (
              <div key={row} className={shared.skeletonRow} aria-hidden="true">
                <span className={shared.skeletonBar} style={{ flex: 0.9 }} />
                <span className={shared.skeletonBar} style={{ flex: 1.8 }} />
                <span className={shared.skeletonBar} style={{ flex: 1 }} />
                <span className={shared.skeletonBar} style={{ flex: 1 }} />
                <span className={shared.skeletonBar} style={{ flex: 2.2 }} />
                <span className={shared.skeletonBar} style={{ flex: 1 }} />
              </div>
            ))}
          </div>
        </section>
      </div>
    );
  }

  if (!firstPage) {
    return (
      <div className={shared.page}>
        <nav aria-label="Breadcrumb" className={styles.crumbs}>
          <Link to="/scenarios" className={shared.backLink}>
            Scenarios
          </Link>
          <span className={styles.crumbSeparator} aria-hidden="true">
            /
          </span>
          <Link to="/trends" className={shared.backLink}>
            Trends
          </Link>
        </nav>
        <header className={shared.pageHeader}>
          <div className={shared.titleGroup}>
            <h1 className={shared.title}>Scenario trends</h1>
          </div>
        </header>
        <section className={shared.section} aria-label="Scenario verdict history">
          <div className={shared.statePanel} role="alert">
            <h2 className={shared.stateTitle}>{errorTitle(error)}</h2>
            <p className={shared.stateCopy}>{errorDetail(error)}</p>
            {error instanceof ApiError && error.requestId ? (
              <p className={shared.errorDetail}>Request {error.requestId}</p>
            ) : null}
            <div className={shared.stateActions}>
              {notFound ? (
                <Button size="sm" onClick={() => navigate("/scenarios")}>
                  Back to scenarios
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
        </section>
      </div>
    );
  }

  const scenario = firstPage.scenario;
  const totals = firstPage.totals;
  const total = firstPage.total;
  const recent = items.slice(0, STRIP_LIMIT);

  return (
    <div className={shared.page}>
      <nav aria-label="Breadcrumb" className={styles.crumbs}>
        <Link to="/scenarios" className={shared.backLink}>
          Scenarios
        </Link>
        <span className={styles.crumbSeparator} aria-hidden="true">
          /
        </span>
        <span className={styles.crumbCurrent} aria-current="page">
          {scenario.name}
        </span>
      </nav>
      <header className={shared.pageHeader}>
        <div className={shared.titleGroup}>
          <div className={shared.titleRow}>
            <h1 className={shared.title}>{scenario.name}</h1>
            <Badge tone="neutral" mono>
              v{scenario.latest_version}
            </Badge>
          </div>
          <p className={shared.subtitle}>
            {scenario.description ?? "Verdict history across runs for this scenario."}
          </p>
          <div className={styles.titleMeta}>
            <span className={shared.cellSecondary}>{shortId(scenario.id)}</span>
            {scenario.tags.slice(0, 5).map((tag) => (
              <Badge key={tag} tone="neutral">
                {tag}
              </Badge>
            ))}
            {scenario.tags.length > 5 ? (
              <Badge tone="neutral">+{scenario.tags.length - 5}</Badge>
            ) : null}
          </div>
        </div>
        <div className={shared.headerActions}>
          <Link to="/trends" className={styles.secondaryLink}>
            All trends
          </Link>
          <Link to={`/scenarios/${scenario.id}`} className={styles.secondaryLink}>
            Open scenario
          </Link>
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

      <section className={shared.section} aria-label="Scenario verdicts">
        {total === 0 ? (
          <div className={shared.statePanel}>
            <h2 className={shared.stateTitle}>No verdicts for this scenario yet</h2>
            <p className={shared.stateCopy}>
              This scenario has not been part of a replay run yet. Run <code>bv compare</code> with
              it and each run adds a point to its history, with baseline and candidate pass rates
              and the statistical verdict.
            </p>
            <pre className={shared.codeBlock}>
              bv compare scenario.yaml --baseline-agent pkg:baseline --candidate-agent pkg:candidate
              --api-url http://localhost:8000 --api-key bv_...
            </pre>
            <div className={shared.stateActions}>
              <Button
                size="sm"
                variant="secondary"
                loading={query.isFetching}
                onClick={() => void query.refetch()}
              >
                Refresh
              </Button>
              <Button size="sm" onClick={() => navigate(`/scenarios/${scenario.id}`)}>
                Open scenario
              </Button>
            </div>
          </div>
        ) : (
          <>
            <div className={styles.overview}>
              <div className={styles.stats}>
                <div className={styles.stat}>
                  <span className={styles.statLabel}>Total verdicts</span>
                  <span className={styles.statValue}>{total}</span>
                </div>
                <div className={styles.stat}>
                  <span className={styles.statLabel}>Pass</span>
                  <span
                    className={cx(
                      styles.statValue,
                      totals.pass_count === 0 ? shared.countZero : undefined,
                    )}
                  >
                    {totals.pass_count}
                  </span>
                </div>
                <div className={styles.stat}>
                  <span className={styles.statLabel}>Regression</span>
                  <span
                    className={cx(
                      styles.statValue,
                      totals.regression_count === 0 ? shared.countZero : shared.countDanger,
                    )}
                  >
                    {totals.regression_count}
                  </span>
                </div>
                <div className={styles.stat}>
                  <span className={styles.statLabel}>Flaky</span>
                  <span
                    className={cx(
                      styles.statValue,
                      totals.flaky_count === 0 ? shared.countZero : shared.countWarning,
                    )}
                  >
                    {totals.flaky_count}
                  </span>
                </div>
                <div className={styles.stat}>
                  <span className={styles.statLabel}>Improved</span>
                  <span
                    className={cx(
                      styles.statValue,
                      totals.improved_count === 0 ? shared.countZero : shared.countAccent,
                    )}
                  >
                    {totals.improved_count}
                  </span>
                </div>
              </div>
              <div className={styles.stripBlock}>
                <span className={styles.stripLabel}>Recent verdicts</span>
                <VerdictStrip
                  label={`Recent verdicts for ${scenario.name}`}
                  points={recent.map((point) => ({
                    verdict: point.verdict,
                    label: `${VERDICT_LABELS[point.verdict]} · ${point.run_name} · ${point.candidate_name}`,
                  }))}
                />
                <span className={styles.stripMeta}>
                  {total > recent.length
                    ? `Latest ${recent.length} of ${pluralize(total, "verdict")}, oldest to newest`
                    : `${pluralize(recent.length, "verdict")}, oldest to newest`}
                </span>
              </div>
            </div>
            <p className={shared.tableMeta} aria-live="polite">
              <span>
                {pluralize(items.length, "verdict")} shown
                {query.hasNextPage ? " · older verdicts available" : ""}
              </span>
            </p>
            <Table label="Scenario verdict history" interactive>
              <THead>
                <Tr>
                  <Th>Verdict</Th>
                  <Th>Run</Th>
                  <Th align="right">Baseline</Th>
                  <Th align="right">Candidate</Th>
                  <Th align="right">Flakiness</Th>
                  <Th>Reason</Th>
                  <Th>Created</Th>
                  <Th>Evidence</Th>
                </Tr>
              </THead>
              <TBody>
                {items.map((point) => {
                  const created = formatTimestampParts(point.created_at);
                  return (
                    <Tr key={point.verdict_id}>
                      <Td>
                        <VerdictBadge verdict={point.verdict} />
                      </Td>
                      <Td>
                        <div className={styles.runCell}>
                          <Link to={`/runs/${point.run_id}`} className={styles.runLink}>
                            {point.run_name}
                          </Link>
                          <span className={styles.subText}>
                            {point.candidate_name} · v{point.scenario_version}
                          </span>
                        </div>
                      </Td>
                      <Td align="right" numeric>
                        <div className={styles.rateCell}>
                          <span className={styles.rateCount}>
                            {point.baseline_passed}/{point.repeats}
                          </span>
                          <span className={styles.ratePercent}>
                            {formatPercent(point.baseline_pass_rate)}
                          </span>
                        </div>
                      </Td>
                      <Td align="right" numeric>
                        <div className={styles.rateCell}>
                          <span className={styles.rateCount}>
                            {point.candidate_passed}/{point.repeats}
                          </span>
                          <span className={styles.ratePercent}>
                            {formatPercent(point.candidate_pass_rate)}
                          </span>
                        </div>
                      </Td>
                      <Td align="right" numeric>
                        <div className={styles.flakyCell}>
                          <span className={styles.flakyScore}>
                            {formatScore(point.flakiness_score)}
                          </span>
                          <span className={styles.ratePercent}>
                            {formatNoiseMargin(point.noise_margin)}
                          </span>
                        </div>
                      </Td>
                      <Td>
                        <span className={styles.reason} title={point.reason}>
                          {point.reason}
                        </span>
                      </Td>
                      <Td>
                        <div className={shared.cellStack}>
                          <span className={shared.timestampDate}>{created.date}</span>
                          {created.time ? (
                            <span className={shared.cellSecondary}>{created.time}</span>
                          ) : null}
                        </div>
                      </Td>
                      <Td>
                        <Link
                          to={`/runs/${point.run_id}/scenarios/${point.scenario_id}`}
                          className={styles.actionLink}
                        >
                          Compare
                        </Link>
                      </Td>
                    </Tr>
                  );
                })}
              </TBody>
            </Table>
            {query.isFetchNextPageError ? (
              <div className={shared.nextPageError} role="alert">
                <span>Couldn't load older verdicts. {errorDetail(error)}</span>
                <Button
                  size="sm"
                  variant="secondary"
                  loading={query.isFetchingNextPage}
                  onClick={() => void query.fetchNextPage()}
                >
                  Retry
                </Button>
              </div>
            ) : query.hasNextPage ? (
              <div className={shared.loadMoreRow}>
                <Button
                  size="sm"
                  variant="secondary"
                  loading={query.isFetchingNextPage}
                  onClick={() => void query.fetchNextPage()}
                >
                  Load older verdicts
                </Button>
              </div>
            ) : null}
          </>
        )}
      </section>
    </div>
  );
}
