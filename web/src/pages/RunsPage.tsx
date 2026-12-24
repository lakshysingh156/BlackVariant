import { useInfiniteQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError } from "../api/client";
import { listRuns } from "../api/runs";
import type { VerdictFilter } from "../api/types";
import { VerdictBadge } from "../components/VerdictBadge";
import { VerdictDistributionBar } from "../components/VerdictDistributionBar";
import { Button, DropdownMenu, DropdownTrigger, Table, TBody, Td, Th, THead, Tr } from "../design";
import { cx } from "../lib/cx";
import { formatTimestampParts, pluralize, shortId } from "../lib/format";
import { VERDICT_LABELS, VERDICT_ORDER } from "../lib/verdict";
import shared from "../styles/console.module.css";

const PAGE_SIZE = 25;
type SortOrder = "newest" | "oldest";

const FILTERS: readonly { id: VerdictFilter; label: string }[] = [
  { id: "all", label: "All" },
  ...VERDICT_ORDER.map((verdict) => ({ id: verdict, label: VERDICT_LABELS[verdict] })),
];

function errorTitle(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return "Session expired";
    if (error.status === 0) return "API unreachable";
    return "Couldn't load runs";
  }
  return "Couldn't load runs";
}

function errorDetail(error: unknown): string {
  if (error instanceof ApiError) {
    return error.detail;
  }
  return "Something went wrong while loading runs. Retry in a moment.";
}

function countClass(count: number, tone: "danger" | "warning" | "accent"): string {
  if (count === 0) return cx(shared.countZero);
  if (tone === "danger") return cx(shared.countDanger);
  if (tone === "warning") return cx(shared.countWarning);
  return cx(shared.countAccent);
}

export default function RunsPage() {
  const [filter, setFilter] = useState<VerdictFilter>("all");
  const [order, setOrder] = useState<SortOrder>("newest");

  const query = useInfiniteQuery({
    queryKey: ["runs", { verdict: filter, order }],
    queryFn: ({ pageParam, signal }) =>
      listRuns(
        {
          limit: PAGE_SIZE,
          cursor: pageParam,
          verdict: filter === "all" ? undefined : filter,
          order,
        },
        signal,
      ),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
  });

  const runs = useMemo(() => query.data?.pages.flatMap((page) => page.items) ?? [], [query.data]);
  const totals = useMemo(() => {
    const sums = { scenarios: 0, pass: 0, regression: 0, flaky: 0, improved: 0 };
    for (const run of runs) {
      sums.scenarios += run.scenario_count;
      sums.pass += run.pass_count;
      sums.regression += run.regression_count;
      sums.flaky += run.flaky_count;
      sums.improved += run.improved_count;
    }
    return sums;
  }, [runs]);
  const error = query.error;
  const sortLabel = order === "newest" ? "Newest first" : "Oldest first";

  return (
    <div className={shared.page}>
      <header className={shared.pageHeader}>
        <div className={shared.titleGroup}>
          <p className={shared.eyebrow}>Replays</p>
          <h1 className={shared.title}>Runs</h1>
          <p className={shared.subtitle}>
            Replay runs uploaded from the CLI. Open a run to inspect scenario verdicts.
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

      <section className={shared.section} aria-label="Run list">
        <div className={shared.toolbar}>
          <div className={shared.filterGroup} role="group" aria-label="Filter runs by verdict">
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
          <DropdownMenu
            label="Sort runs"
            align="end"
            selectionMode="radio"
            selectedId={order}
            trigger={
              <DropdownTrigger className={shared.sortTrigger} aria-label="Sort runs">
                {sortLabel}
              </DropdownTrigger>
            }
            items={[
              { id: "newest", label: "Newest first", onSelect: () => setOrder("newest") },
              { id: "oldest", label: "Oldest first", onSelect: () => setOrder("oldest") },
            ]}
          />
        </div>

        {query.isPending ? (
          <div role="status" aria-busy="true" className={shared.skeleton}>
            <span className="bv-visually-hidden">Loading runs</span>
            {[0, 1, 2, 3, 4, 5].map((row) => (
              <div key={row} className={shared.skeletonRow} aria-hidden="true">
                <span className={shared.skeletonBar} style={{ flex: 2.5 }} />
                <span className={shared.skeletonBar} style={{ flex: 1.2 }} />
                <span className={shared.skeletonBar} style={{ flex: 2 }} />
                <span className={shared.skeletonBar} style={{ flex: 0.8 }} />
                <span className={shared.skeletonBar} style={{ flex: 0.8 }} />
                <span className={shared.skeletonBar} style={{ flex: 1.4 }} />
              </div>
            ))}
          </div>
        ) : query.isError && runs.length === 0 ? (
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
        ) : runs.length === 0 ? (
          <div className={shared.statePanel}>
            <h2 className={shared.stateTitle}>
              {filter === "all" ? "No runs yet" : "No runs match this filter"}
            </h2>
            <p className={shared.stateCopy}>
              {filter === "all"
                ? "Upload a replay comparison from the CLI and it will appear here with per-scenario verdicts."
                : "No runs have this verdict in the connected project. Clear the filter to see everything."}
            </p>
            {filter === "all" ? (
              <pre className={shared.codeBlock}>
                bv compare scenario.yaml --baseline-agent pkg:baseline --candidate-agent
                pkg:candidate --api-url http://localhost:8000 --api-key bv_...
              </pre>
            ) : null}
            <div className={shared.stateActions}>
              {filter === "all" ? (
                <Button size="sm" loading={query.isFetching} onClick={() => void query.refetch()}>
                  Refresh
                </Button>
              ) : (
                <Button size="sm" onClick={() => setFilter("all")}>
                  Show all runs
                </Button>
              )}
            </div>
          </div>
        ) : (
          <>
            <div className={shared.statGrid} role="group" aria-label="Loaded run totals">
              <div className={shared.statCard}>
                <span className={shared.statLabel}>Runs loaded</span>
                <span className={shared.statValue}>{runs.length}</span>
              </div>
              <div className={shared.statCard}>
                <span className={shared.statLabel}>Scenarios</span>
                <span className={shared.statValue}>{totals.scenarios}</span>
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
                {pluralize(runs.length, "run")} loaded
                {query.hasNextPage ? " · more available" : ""}
              </span>
            </p>
            <Table label="Runs" interactive>
              <THead>
                <Tr>
                  <Th>Run</Th>
                  <Th>Verdict</Th>
                  <Th>Candidate</Th>
                  <Th align="right">Scenarios</Th>
                  <Th align="right">Pass</Th>
                  <Th align="right">Regression</Th>
                  <Th align="right">Flaky</Th>
                  <Th align="right">Improved</Th>
                  <Th>Created</Th>
                </Tr>
              </THead>
              <TBody>
                {runs.map((run) => {
                  const created = formatTimestampParts(run.created_at);
                  return (
                    <Tr key={run.id}>
                      <Td>
                        <div className={shared.runNameCell}>
                          <Link to={`/runs/${run.id}`} className={shared.runLink} title={run.name}>
                            {run.name}
                          </Link>
                          <span className={shared.cellSecondary}>{shortId(run.id)}</span>
                        </div>
                      </Td>
                      <Td>
                        <div className={shared.cellStack}>
                          <VerdictBadge verdict={run.verdict} />
                          <VerdictDistributionBar
                            pass={run.pass_count}
                            regression={run.regression_count}
                            flaky={run.flaky_count}
                            improved={run.improved_count}
                            width={76}
                            height={5}
                          />
                        </div>
                      </Td>
                      <Td>
                        <span className={shared.candidateName} title={run.candidate.name}>
                          {run.candidate.name}
                        </span>
                      </Td>
                      <Td align="right" numeric>
                        {run.scenario_count}
                      </Td>
                      <Td align="right" numeric>
                        <span className={run.pass_count === 0 ? cx(shared.countZero) : undefined}>
                          {run.pass_count}
                        </span>
                      </Td>
                      <Td align="right" numeric>
                        <span className={countClass(run.regression_count, "danger")}>
                          {run.regression_count}
                        </span>
                      </Td>
                      <Td align="right" numeric>
                        <span className={countClass(run.flaky_count, "warning")}>
                          {run.flaky_count}
                        </span>
                      </Td>
                      <Td align="right" numeric>
                        <span className={countClass(run.improved_count, "accent")}>
                          {run.improved_count}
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
                    </Tr>
                  );
                })}
              </TBody>
            </Table>
            {query.isFetchNextPageError ? (
              <div className={shared.nextPageError} role="alert">
                <span>Couldn't load more runs. {errorDetail(error)}</span>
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
                  Load more runs
                </Button>
              </div>
            ) : null}
          </>
        )}
      </section>
    </div>
  );
}
