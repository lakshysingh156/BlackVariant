import { useInfiniteQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ApiError } from "../api/client";
import { listTrends } from "../api/trends";
import { VerdictBadge } from "../components/VerdictBadge";
import { TrendSparkline } from "../components/TrendSparkline";
import { VerdictStrip } from "../components/VerdictStrip";
import { Button, Table, TBody, Td, Th, THead, Tr } from "../design";
import { useAuth } from "../lib/auth";
import { cx } from "../lib/cx";
import { formatTimestampParts, pluralize, shortId } from "../lib/format";
import { VERDICT_LABELS } from "../lib/verdict";
import shared from "../styles/console.module.css";
import styles from "./TrendsPage.module.css";

const PAGE_SIZE = 25;

function errorTitle(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return "Session expired";
    if (error.status === 0) return "API unreachable";
  }
  return "Couldn't load trends";
}

function errorDetail(error: unknown): string {
  if (error instanceof ApiError) return error.detail;
  return "Something went wrong while loading trends. Retry in a moment.";
}

function countClass(count: number, tone: "danger" | "warning" | "accent"): string {
  if (count === 0) return cx(shared.countZero);
  if (tone === "danger") return cx(shared.countDanger);
  if (tone === "warning") return cx(shared.countWarning);
  return cx(shared.countAccent);
}

export default function TrendsPage() {
  const { canWrite } = useAuth();
  const navigate = useNavigate();

  const query = useInfiniteQuery({
    queryKey: ["trends"],
    queryFn: ({ pageParam, signal }) => listTrends({ limit: PAGE_SIZE, cursor: pageParam }, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
  });

  const items = useMemo(() => query.data?.pages.flatMap((page) => page.items) ?? [], [query.data]);
  const totals = useMemo(() => {
    const sums = { verdicts: 0, pass: 0, regression: 0, flaky: 0, improved: 0 };
    for (const entry of items) {
      sums.verdicts += entry.total;
      sums.pass += entry.totals.pass_count;
      sums.regression += entry.totals.regression_count;
      sums.flaky += entry.totals.flaky_count;
      sums.improved += entry.totals.improved_count;
    }
    return sums;
  }, [items]);
  const error = query.error;

  return (
    <div className={shared.page}>
      <header className={shared.pageHeader}>
        <div className={shared.titleGroup}>
          <p className={shared.eyebrow}>History</p>
          <h1 className={shared.title}>Trends</h1>
          <p className={shared.subtitle}>
            Verdict history per scenario across runs, newest activity first. Open a scenario to see
            every verdict and its evidence.
          </p>
        </div>
        <div className={shared.headerActions}>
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

      <section className={shared.section} aria-label="Scenario trends">
        {query.isPending ? (
          <div role="status" aria-busy="true" className={shared.skeleton}>
            <span className="bv-visually-hidden">Loading trends</span>
            {[0, 1, 2, 3, 4, 5].map((row) => (
              <div key={row} className={shared.skeletonRow} aria-hidden="true">
                <span className={shared.skeletonBar} style={{ flex: 2.4 }} />
                <span className={shared.skeletonBar} style={{ flex: 1 }} />
                <span className={shared.skeletonBar} style={{ flex: 1.6 }} />
                <span className={shared.skeletonBar} style={{ flex: 0.7 }} />
                <span className={shared.skeletonBar} style={{ flex: 0.7 }} />
                <span className={shared.skeletonBar} style={{ flex: 1.2 }} />
              </div>
            ))}
          </div>
        ) : query.isError && items.length === 0 ? (
          <div className={shared.statePanel} role="alert">
            <h2 className={shared.stateTitle}>{errorTitle(error)}</h2>
            <p className={shared.stateCopy}>{errorDetail(error)}</p>
            {error instanceof ApiError && error.requestId ? (
              <p className={shared.errorDetail}>Request {error.requestId}</p>
            ) : null}
            <div className={shared.stateActions}>
              <Button size="sm" loading={query.isFetching} onClick={() => void query.refetch()}>
                Retry
              </Button>
            </div>
          </div>
        ) : items.length === 0 ? (
          <div className={shared.statePanel}>
            <h2 className={shared.stateTitle}>No verdict history yet</h2>
            <p className={shared.stateCopy}>
              Upload a replay run from the CLI and every scenario in it starts a verdict history
              here. Each run records one point per scenario, with baseline and candidate pass rates.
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
              <Button size="sm" onClick={() => navigate("/scenarios")}>
                View scenarios
              </Button>
            </div>
          </div>
        ) : (
          <>
            <div className={shared.statGrid} role="group" aria-label="Loaded trend totals">
              <div className={shared.statCard}>
                <span className={shared.statLabel}>Tracked scenarios</span>
                <span className={shared.statValue}>{items.length}</span>
              </div>
              <div className={shared.statCard}>
                <span className={shared.statLabel}>Total verdicts</span>
                <span className={shared.statValue}>{totals.verdicts}</span>
              </div>
              <div className={shared.statCard}>
                <span className={shared.statLabel}>Passed</span>
                <span className={shared.statValue}>{totals.pass}</span>
              </div>
              <div className={shared.statCard}>
                <span className={shared.statLabel}>Regressions</span>
                <span
                  className={
                    totals.regression > 0
                      ? cx(shared.statValue, shared.countDanger)
                      : shared.statValue
                  }
                >
                  {totals.regression}
                </span>
              </div>
              <div className={shared.statCard}>
                <span className={shared.statLabel}>Flaky</span>
                <span
                  className={
                    totals.flaky > 0 ? cx(shared.statValue, shared.countWarning) : shared.statValue
                  }
                >
                  {totals.flaky}
                </span>
              </div>
              <div className={shared.statCard}>
                <span className={shared.statLabel}>Improved</span>
                <span
                  className={
                    totals.improved > 0
                      ? cx(shared.statValue, shared.countAccent)
                      : shared.statValue
                  }
                >
                  {totals.improved}
                </span>
              </div>
            </div>
            <p className={shared.tableMeta} aria-live="polite">
              <span>
                {pluralize(items.length, "scenario")} tracked
                {query.hasNextPage ? " · more available" : ""}
              </span>
            </p>
            <Table label="Scenario trends" interactive>
              <THead>
                <Tr>
                  <Th>Scenario</Th>
                  <Th>Latest verdict</Th>
                  <Th>Latest run</Th>
                  <Th align="right">Pass</Th>
                  <Th align="right">Regression</Th>
                  <Th align="right">Flaky</Th>
                  <Th align="right">Improved</Th>
                  <Th>Updated</Th>
                  <Th>Edit</Th>
                </Tr>
              </THead>
              <TBody>
                {items.map((entry) => {
                  const scenario = entry.scenario;
                  const latest = entry.latest;
                  const updated = formatTimestampParts(entry.latest_at);
                  return (
                    <Tr key={scenario.id}>
                      <Td>
                        <div className={styles.scenarioCell}>
                          <Link
                            to={`/scenarios/${scenario.id}/trends`}
                            className={styles.scenarioName}
                            title={scenario.name}
                          >
                            {scenario.name}
                          </Link>
                          <span className={shared.cellSecondary}>
                            {shortId(scenario.id)} · v{scenario.latest_version}
                          </span>
                          <div className={styles.stripLine}>
                            <TrendSparkline points={entry.recent} />
                            <VerdictStrip
                              label={`Verdict history for ${scenario.name}`}
                              points={entry.recent.map((point) => ({
                                verdict: point.verdict,
                                label: `${VERDICT_LABELS[point.verdict]} · ${point.run_name} · ${point.candidate_name}`,
                              }))}
                            />
                            <span className={styles.stripMeta}>
                              {pluralize(entry.total, "verdict")}
                            </span>
                          </div>
                        </div>
                      </Td>
                      <Td>
                        <div className={styles.latestCell}>
                          <VerdictBadge verdict={latest.verdict} />
                          <span className={shared.cellSecondary}>
                            {latest.baseline_passed}/{latest.repeats} → {latest.candidate_passed}/
                            {latest.repeats}
                          </span>
                        </div>
                      </Td>
                      <Td>
                        <div className={styles.runCell}>
                          <Link to={`/runs/${latest.run_id}`} className={styles.runLink}>
                            {latest.run_name}
                          </Link>
                          <span className={styles.subText}>{latest.candidate_name}</span>
                        </div>
                      </Td>
                      <Td align="right" numeric>
                        <span
                          className={
                            entry.totals.pass_count === 0 ? cx(shared.countZero) : undefined
                          }
                        >
                          {entry.totals.pass_count}
                        </span>
                      </Td>
                      <Td align="right" numeric>
                        <span className={countClass(entry.totals.regression_count, "danger")}>
                          {entry.totals.regression_count}
                        </span>
                      </Td>
                      <Td align="right" numeric>
                        <span className={countClass(entry.totals.flaky_count, "warning")}>
                          {entry.totals.flaky_count}
                        </span>
                      </Td>
                      <Td align="right" numeric>
                        <span className={countClass(entry.totals.improved_count, "accent")}>
                          {entry.totals.improved_count}
                        </span>
                      </Td>
                      <Td>
                        <div className={shared.cellStack}>
                          <span className={shared.timestampDate}>{updated.date}</span>
                          {updated.time ? (
                            <span className={shared.cellSecondary}>{updated.time}</span>
                          ) : null}
                        </div>
                      </Td>
                      <Td>
                        <Link to={`/scenarios/${scenario.id}`} className={styles.actionLink}>
                          {canWrite ? "Edit YAML" : "View YAML"}
                        </Link>
                      </Td>
                    </Tr>
                  );
                })}
              </TBody>
            </Table>
            {query.isFetchNextPageError ? (
              <div className={shared.nextPageError} role="alert">
                <span>Couldn't load more scenarios. {errorDetail(error)}</span>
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
                  Load more scenarios
                </Button>
              </div>
            ) : null}
          </>
        )}
      </section>
    </div>
  );
}
