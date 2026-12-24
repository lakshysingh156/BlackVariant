import { useInfiniteQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError } from "../api/client";
import { listScenarios } from "../api/scenarios";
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
import { useAuth } from "../lib/auth";
import { formatTimestampParts, pluralize, shortId } from "../lib/format";
import shared from "../styles/console.module.css";
import styles from "./ScenariosPage.module.css";

const PAGE_SIZE = 25;
type SortOrder = "newest" | "oldest";

function errorTitle(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return "Session expired";
    if (error.status === 0) return "API unreachable";
  }
  return "Couldn't load scenarios";
}

function errorDetail(error: unknown): string {
  if (error instanceof ApiError) return error.detail;
  return "Something went wrong while loading scenarios. Retry in a moment.";
}

export default function ScenariosPage() {
  const { canWrite } = useAuth();
  const [tag, setTag] = useState<string | null>(null);
  const [order, setOrder] = useState<SortOrder>("newest");

  const query = useInfiniteQuery({
    queryKey: ["scenarios", { tag, order }],
    queryFn: ({ pageParam, signal }) =>
      listScenarios({ limit: PAGE_SIZE, cursor: pageParam, tag: tag ?? undefined, order }, signal),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
  });

  const scenarios = useMemo(
    () => query.data?.pages.flatMap((page) => page.items) ?? [],
    [query.data],
  );
  const tags = useMemo(() => {
    const found = new Set<string>();
    for (const scenario of scenarios) {
      for (const name of scenario.tags) found.add(name);
    }
    if (tag) found.add(tag);
    return Array.from(found).sort((left, right) => left.localeCompare(right));
  }, [scenarios, tag]);
  const totals = useMemo(() => {
    let tagged = 0;
    let latestVersion = 0;
    const names = new Set<string>();
    for (const scenario of scenarios) {
      if (scenario.tags.length > 0) tagged += 1;
      for (const name of scenario.tags) names.add(name);
      latestVersion = Math.max(latestVersion, scenario.latest_version);
    }
    return { uniqueTags: names.size, tagged, latestVersion };
  }, [scenarios]);

  const error = query.error;
  const sortLabel = order === "newest" ? "Newest first" : "Oldest first";
  const tagLabel = tag ? `Tag: ${tag}` : "All tags";

  return (
    <div className={shared.page}>
      <header className={shared.pageHeader}>
        <div className={shared.titleGroup}>
          <p className={shared.eyebrow}>Regression suite</p>
          <h1 className={shared.title}>Scenarios</h1>
          <p className={shared.subtitle}>
            Versioned regression scenarios. Edit the YAML and every save creates an immutable
            version.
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
          {canWrite ? (
            <Link to="/scenarios/new" className={styles.primaryLink}>
              New scenario
            </Link>
          ) : (
            <Badge tone="warning">Viewer · read-only</Badge>
          )}
        </div>
      </header>

      <section className={shared.section} aria-label="Scenario list">
        <div className={shared.toolbar}>
          <div className={shared.toolbarGroup}>
            <DropdownMenu
              label="Filter by tag"
              selectionMode="radio"
              selectedId={tag ? `tag:${tag}` : "all"}
              trigger={
                <DropdownTrigger className={shared.sortTrigger} aria-label="Filter by tag">
                  {tagLabel}
                </DropdownTrigger>
              }
              items={[
                { id: "all", label: "All tags", onSelect: () => setTag(null) },
                ...(tags.length > 0 ? (["separator"] as const) : []),
                ...tags.map((name) => ({
                  id: `tag:${name}`,
                  label: name,
                  onSelect: () => setTag(name),
                })),
              ]}
            />
          </div>
          <DropdownMenu
            label="Sort scenarios"
            align="end"
            selectionMode="radio"
            selectedId={order}
            trigger={
              <DropdownTrigger className={shared.sortTrigger} aria-label="Sort scenarios">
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
            <span className="bv-visually-hidden">Loading scenarios</span>
            {[0, 1, 2, 3, 4].map((row) => (
              <div key={row} className={shared.skeletonRow} aria-hidden="true">
                <span className={shared.skeletonBar} style={{ flex: 2.6 }} />
                <span className={shared.skeletonBar} style={{ flex: 1.4 }} />
                <span className={shared.skeletonBar} style={{ flex: 0.6 }} />
                <span className={shared.skeletonBar} style={{ flex: 1.4 }} />
              </div>
            ))}
          </div>
        ) : query.isError && scenarios.length === 0 ? (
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
        ) : scenarios.length === 0 ? (
          <div className={shared.statePanel}>
            <h2 className={shared.stateTitle}>
              {tag ? "No scenarios with this tag" : "No scenarios yet"}
            </h2>
            <p className={shared.stateCopy}>
              {tag
                ? "No scenario in the connected project has that tag. Clear the tag filter to see everything."
                : canWrite
                  ? "Create a scenario in the YAML editor: set the user turns, fake-tool simulation and success checks. Saving stores it as immutable version 1."
                  : "No scenarios have been added to this project yet. A member or owner can create the first one."}
            </p>
            <div className={shared.stateActions}>
              {tag ? (
                <Button size="sm" onClick={() => setTag(null)}>
                  Show all scenarios
                </Button>
              ) : (
                <>
                  {canWrite ? (
                    <Link to="/scenarios/new" className={styles.primaryLink}>
                      New scenario
                    </Link>
                  ) : null}
                  <Button
                    size="sm"
                    variant="secondary"
                    loading={query.isFetching}
                    onClick={() => void query.refetch()}
                  >
                    Refresh
                  </Button>
                </>
              )}
            </div>
          </div>
        ) : (
          <>
            <div className={shared.statGrid} role="group" aria-label="Loaded scenario totals">
              <div className={shared.statCard}>
                <span className={shared.statLabel}>Scenarios loaded</span>
                <span className={shared.statValue}>{scenarios.length}</span>
              </div>
              <div className={shared.statCard}>
                <span className={shared.statLabel}>Unique tags</span>
                <span className={shared.statValue}>{totals.uniqueTags}</span>
              </div>
              <div className={shared.statCard}>
                <span className={shared.statLabel}>Tagged</span>
                <span className={shared.statValue}>{totals.tagged}</span>
              </div>
              <div className={shared.statCard}>
                <span className={shared.statLabel}>Latest version</span>
                <span className={shared.statValue}>v{totals.latestVersion}</span>
              </div>
            </div>
            <p className={shared.tableMeta} aria-live="polite">
              <span>
                {pluralize(scenarios.length, "scenario")} loaded
                {query.hasNextPage ? " · more available" : ""}
              </span>
            </p>
            <Table label="Scenarios" interactive>
              <THead>
                <Tr>
                  <Th>Scenario</Th>
                  <Th>Tags</Th>
                  <Th align="right">Version</Th>
                  <Th>Updated</Th>
                  <Th>History</Th>
                </Tr>
              </THead>
              <TBody>
                {scenarios.map((scenario) => {
                  const updated = formatTimestampParts(scenario.updated_at);
                  const visibleTags = scenario.tags.slice(0, 3);
                  const hiddenTags = scenario.tags.length - visibleTags.length;
                  return (
                    <Tr key={scenario.id}>
                      <Td>
                        <div className={styles.scenarioCell}>
                          <Link
                            to={`/scenarios/${scenario.id}`}
                            className={styles.scenarioName}
                            title={scenario.name}
                          >
                            {scenario.name}
                          </Link>
                          {scenario.description ? (
                            <span className={styles.description} title={scenario.description}>
                              {scenario.description}
                            </span>
                          ) : null}
                          <span className={shared.cellSecondary}>{shortId(scenario.id)}</span>
                        </div>
                      </Td>
                      <Td>
                        {scenario.tags.length === 0 ? (
                          <span className={shared.cellSecondary}>No tags</span>
                        ) : (
                          <div className={styles.tagCell}>
                            {visibleTags.map((name) => (
                              <Badge key={name} tone="neutral">
                                {name}
                              </Badge>
                            ))}
                            {hiddenTags > 0 ? (
                              <span
                                className={styles.tagOverflow}
                                title={scenario.tags.slice(3).join(", ")}
                              >
                                +{hiddenTags}
                              </span>
                            ) : null}
                          </div>
                        )}
                      </Td>
                      <Td align="right" numeric>
                        <span className={styles.version}>v{scenario.latest_version}</span>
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
                        <Link
                          to={`/scenarios/${scenario.id}/trends`}
                          className={styles.historyLink}
                        >
                          Trends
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
