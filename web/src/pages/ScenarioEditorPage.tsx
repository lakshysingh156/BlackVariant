import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";
import { Link, useBlocker, useNavigate, useParams } from "react-router-dom";

import { ApiError } from "../api/client";
import {
  addScenarioVersion,
  createScenario,
  getScenario,
  listScenarioVersions,
  validateScenario,
} from "../api/scenarios";
import type {
  ScenarioDetail,
  ScenarioValidationKind,
  ScenarioVersionDetail,
  ScenarioVersionListResponse,
  ScenarioVersionMeta,
} from "../api/types";
import { Badge, Button, Dialog } from "../design";
import { useAuth } from "../lib/auth";
import { cx } from "../lib/cx";
import { formatTimestamp, pluralize, shortId } from "../lib/format";
import shared from "../styles/console.module.css";
import styles from "./ScenarioEditorPage.module.css";

const VALIDATE_DEBOUNCE_MS = 400;
const MAX_YAML_BYTES = 131_072;
const utf8Encoder = new TextEncoder();

function utf8ByteLength(text: string): number {
  return utf8Encoder.encode(text).length;
}

function versionMeta(version: ScenarioVersionDetail): ScenarioVersionMeta {
  return {
    version: version.version,
    schema_version: version.schema_version,
    source_trace_id: version.source_trace_id,
    created_at: version.created_at,
  };
}

const STARTER_YAML = `scenario_version: 1
name: Refund ORD-1001
description: Customer asks for a full refund on a delivered order.
tags: [refund]
user_turns:
  - Please refund order ORD-1001
initial_state:
  orders:
    ORD-1001:
      order_id: ORD-1001
      amount_cents: 4999
      refunded_cents: 0
tools:
  get_order: read
  refund_order: write
simulation:
  strategy: exact
  unmatched: fail
checks:
  - type: tool_called
    name: get_order
    args: {order_id: ORD-1001}
  - type: tool_called
    name: refund_order
    args: {order_id: ORD-1001, amount_cents: 4999, reason: customer request}
    mode: exact
  - type: state_equals
    path: orders.ORD-1001.refunded_cents
    value: 4999
  - type: max_steps
    value: 6
  - type: answer_matches
    pattern: '^Refunded'
`;

const KIND_LABELS: Record<ScenarioValidationKind, string> = {
  ok: "Valid",
  too_large: "Too large",
  invalid_yaml: "YAML syntax error",
  too_deep: "Too deeply nested",
  validation: "Schema validation failed",
};

const integerFormatter = new Intl.NumberFormat("en-US");

function errorDetail(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.detail;
  return fallback;
}

function EditorSkeleton() {
  return (
    <div className={shared.page}>
      <div className={styles.skeleton} role="status" aria-busy="true">
        <span className="bv-visually-hidden">Loading scenario</span>
        <span
          className={shared.skeletonBar}
          style={{ width: 140, height: 10 }}
          aria-hidden="true"
        />
        <span
          className={shared.skeletonBar}
          style={{ width: 280, height: 24 }}
          aria-hidden="true"
        />
        <div className={styles.skeletonGrid} aria-hidden="true">
          <div className={cx(styles.skeletonPanel, styles.skeletonEditor)}>
            {[0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map((line) => (
              <span
                key={line}
                className={shared.skeletonBar}
                style={{ width: `${35 + ((line * 17) % 55)}%`, height: 10 }}
              />
            ))}
          </div>
          <div className={styles.skeletonSide}>
            {[0, 1].map((card) => (
              <div key={card} className={styles.skeletonCard}>
                <span className={shared.skeletonBar} style={{ width: "45%" }} />
                <span className={shared.skeletonBar} style={{ width: "85%" }} />
                <span className={shared.skeletonBar} style={{ width: "65%" }} />
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

interface ScenarioEditorProps {
  mode: "new" | "edit";
  initialYaml: string;
  scenario?: ScenarioDetail;
  versions: readonly ScenarioVersionMeta[];
  versionsLoading: boolean;
  versionsError: boolean;
  onRetryVersions: () => void;
}

function ScenarioEditor({
  mode,
  initialYaml,
  scenario,
  versions,
  versionsLoading,
  versionsError,
  onRetryVersions,
}: ScenarioEditorProps) {
  const { canWrite } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [yaml, setYaml] = useState(initialYaml);
  const [baselineYaml, setBaselineYaml] = useState(initialYaml);
  const [debouncedYaml, setDebouncedYaml] = useState(initialYaml);
  const [savedVersion, setSavedVersion] = useState<ScenarioVersionMeta | null>(null);
  const [copyNotice, setCopyNotice] = useState<string | null>(null);
  const allowNavigationRef = useRef(false);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const pendingCaretRef = useRef<number | null>(null);

  const scenarioId = mode === "edit" && scenario ? scenario.id : null;
  const dirty = yaml !== baselineYaml;
  const byteCount = useMemo(() => utf8ByteLength(yaml), [yaml]);
  const debouncedByteCount = useMemo(() => utf8ByteLength(debouncedYaml), [debouncedYaml]);
  const overByteLimit = byteCount > MAX_YAML_BYTES;

  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      dirty && !allowNavigationRef.current && nextLocation.pathname !== currentLocation.pathname,
  );

  useEffect(() => {
    const timer = window.setTimeout(() => setDebouncedYaml(yaml), VALIDATE_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [yaml]);

  const validationQuery = useQuery({
    queryKey: ["scenario-validation", debouncedYaml],
    queryFn: ({ signal }) => validateScenario(debouncedYaml, signal),
    enabled: canWrite && debouncedYaml.length > 0 && debouncedByteCount <= MAX_YAML_BYTES,
    staleTime: 60_000,
    retry: false,
  });

  const {
    mutate: createDraft,
    isPending: isCreating,
    error: createError,
    reset: resetCreate,
  } = useMutation({
    mutationFn: (text: string) => createScenario(text),
    onSuccess: (created) => {
      queryClient.setQueryData(["scenario", created.id], created);
      queryClient.setQueryData<ScenarioVersionListResponse>(["scenario-versions", created.id], {
        items: [versionMeta(created.version)],
      });
      allowNavigationRef.current = true;
      void queryClient.invalidateQueries({ queryKey: ["scenarios"] });
      navigate(`/scenarios/${created.id}`, { replace: true });
    },
  });

  const {
    mutate: appendVersion,
    isPending: isAppending,
    error: versionError,
    reset: resetVersion,
  } = useMutation({
    mutationFn: (text: string) => {
      if (scenarioId === null) {
        throw new Error("A scenario id is required to save a version.");
      }
      return addScenarioVersion(scenarioId, text);
    },
    onSuccess: (version: ScenarioVersionDetail) => {
      const meta = versionMeta(version);
      setYaml(version.yaml);
      setBaselineYaml(version.yaml);
      setSavedVersion(meta);
      queryClient.setQueryData<ScenarioDetail>(["scenario", version.scenario_id], (current) => {
        if (current === undefined) return current;
        return {
          ...current,
          latest_version: Math.max(current.latest_version, version.version),
          updated_at: version.created_at,
        };
      });
      queryClient.setQueryData<ScenarioVersionListResponse>(
        ["scenario-versions", version.scenario_id],
        (current) => {
          const existing = current?.items ?? [];
          const items = [meta, ...existing.filter((item) => item.version !== meta.version)].sort(
            (left, right) => right.version - left.version,
          );
          return { items };
        },
      );
      void queryClient.invalidateQueries({ queryKey: ["scenario", version.scenario_id] });
      void queryClient.invalidateQueries({
        queryKey: ["scenario-versions", version.scenario_id],
      });
      void queryClient.invalidateQueries({ queryKey: ["scenarios"] });
      void queryClient.invalidateQueries({
        queryKey: ["scenario-trends", version.scenario_id],
      });
      void queryClient.invalidateQueries({ queryKey: ["trends"] });
    },
  });

  const isSaving = isCreating || isAppending;
  const saveError = createError ?? versionError;

  const handleYamlChange = (event: ChangeEvent<HTMLTextAreaElement>) => {
    setYaml(event.target.value);
    resetCreate();
    resetVersion();
  };

  const handleYamlKeyDown = (event: ReactKeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key !== "Tab" || !canWrite) return;
    event.preventDefault();
    const target = event.currentTarget;
    const { value, selectionStart, selectionEnd } = target;
    if (event.shiftKey) {
      const lineStart = value.lastIndexOf("\n", selectionStart - 1) + 1;
      const lineEnd = value.indexOf("\n", selectionEnd);
      const end = lineEnd === -1 ? value.length : lineEnd;
      const line = value.slice(lineStart, end);
      const dedented = line.replace(/^ {1,2}/, "");
      const removed = line.length - dedented.length;
      if (removed === 0) return;
      setYaml(`${value.slice(0, lineStart)}${dedented}${value.slice(end)}`);
      pendingCaretRef.current = Math.max(lineStart, selectionStart - removed);
      resetCreate();
      resetVersion();
      return;
    }
    setYaml(`${value.slice(0, selectionStart)}  ${value.slice(selectionEnd)}`);
    pendingCaretRef.current = selectionStart + 2;
    resetCreate();
    resetVersion();
  };

  // Restore the caret after Tab edits; a controlled textarea would otherwise
  // move it to the end of the document on the next render.
  useEffect(() => {
    const caret = pendingCaretRef.current;
    if (caret === null) return;
    pendingCaretRef.current = null;
    textareaRef.current?.setSelectionRange(caret, caret);
  }, [yaml]);

  const copyYaml = useCallback(async () => {
    try {
      await navigator.clipboard.writeText(yaml);
      setCopyNotice("Copied scenario YAML to the clipboard.");
    } catch {
      setCopyNotice("Copy failed. Select the YAML and copy it manually.");
    }
  }, [yaml]);

  useEffect(() => {
    if (copyNotice === null) return;
    const timer = window.setTimeout(() => setCopyNotice(null), 2500);
    return () => window.clearTimeout(timer);
  }, [copyNotice]);

  const showingCurrent = debouncedYaml === yaml;
  const validationChecking =
    yaml.length > 0 &&
    !overByteLimit &&
    (!showingCurrent || validationQuery.isPending || validationQuery.isFetching);
  const validationSettled =
    !overByteLimit && showingCurrent && validationQuery.isSuccess && !validationQuery.isFetching;
  const validation = validationSettled ? validationQuery.data : undefined;
  const validationValid = validation?.valid === true;

  const latestVersion = scenario ? scenario.latest_version : 0;

  const canSave = canWrite && validationValid && !isSaving && (mode === "new" || dirty);

  const save = useCallback(() => {
    if (!canSave) return;
    if (mode === "new") {
      createDraft(yaml);
    } else {
      appendVersion(yaml);
    }
  }, [appendVersion, canSave, createDraft, mode, yaml]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== "s") return;
      event.preventDefault();
      save();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [save]);

  useEffect(() => {
    if (!dirty) return;
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [dirty]);

  const orderedVersions = useMemo(() => {
    const byVersion = new Map<number, ScenarioVersionMeta>();
    for (const version of versions) {
      byVersion.set(version.version, version);
    }
    if (savedVersion !== null) {
      byVersion.set(savedVersion.version, savedVersion);
    }
    return [...byVersion.values()].sort((left, right) => right.version - left.version);
  }, [savedVersion, versions]);
  const newestKnownVersion = Math.max(latestVersion, orderedVersions[0]?.version ?? 0);
  const nextVersion = newestKnownVersion + 1;

  const stayOnPage = () => {
    if (blocker.state === "blocked") blocker.reset();
  };
  const discardChanges = () => {
    if (blocker.state === "blocked") blocker.proceed();
  };

  const displayName =
    validationValid && validation.summary
      ? validation.summary.name
      : mode === "edit" && scenario
        ? scenario.name
        : "New scenario";

  return (
    <>
      <div className={shared.page}>
        <div className={styles.crumbs}>
          <Link to="/scenarios" className={shared.backLink}>
            Scenarios
          </Link>
          <span aria-hidden="true">/</span>
          <span className={styles.crumbCurrent}>{displayName}</span>
        </div>

        <header className={shared.pageHeader}>
          <div className={shared.titleGroup}>
            <p className={shared.eyebrow}>Scenario editor</p>
            <div className={shared.titleRow}>
              <h1 className={shared.title}>{displayName}</h1>
              {mode === "edit" && scenario ? (
                <Badge tone="neutral" mono>
                  v{newestKnownVersion}
                </Badge>
              ) : null}
              {dirty ? (
                <Badge tone="warning" dot>
                  Unsaved changes
                </Badge>
              ) : null}
            </div>
            <p className={shared.subtitle}>
              {mode === "new"
                ? "Start from the template, adjust the YAML, and save version 1. Validation runs as you type."
                : `Immutable versions. Saving appends v${nextVersion} without changing earlier versions.`}
            </p>
          </div>
          <div className={shared.headerActions}>
            {mode === "edit" && scenario ? (
              <Link to={`/scenarios/${scenario.id}/trends`} className={styles.secondaryLink}>
                View trends
              </Link>
            ) : null}
            <Button
              variant="primary"
              size="sm"
              loading={isSaving}
              disabled={!canSave}
              onClick={save}
              title={canWrite ? "Save (Ctrl+S)" : "Viewer access is read-only"}
            >
              {mode === "new" ? "Save scenario" : "Save new version"}
            </Button>
          </div>
        </header>

        {!canWrite ? (
          <p className={styles.readOnlyNotice} role="status">
            You have viewer access to this project. Editing, validating and saving scenarios
            requires the member role.
          </p>
        ) : null}

        {saveError ? (
          <div className={styles.saveError} role="alert">
            <h2 className={styles.saveErrorTitle}>
              {saveError instanceof ApiError ? saveError.title : "Couldn't save scenario"}
            </h2>
            <p className={styles.saveErrorDetail}>
              {errorDetail(saveError, "Something went wrong while saving. Retry in a moment.")}
            </p>
            {saveError instanceof ApiError && saveError.errors.length > 0 ? (
              <ul className={styles.saveErrorList}>
                {saveError.errors.map((fieldError, index) => (
                  <li key={`${fieldError.location}-${String(index)}`}>
                    <span className="bv-mono">{fieldError.location || "scenario"}</span>:{" "}
                    {fieldError.message}
                  </li>
                ))}
              </ul>
            ) : null}
            {saveError instanceof ApiError && saveError.requestId ? (
              <p className={shared.errorDetail}>Request {saveError.requestId}</p>
            ) : null}
          </div>
        ) : null}

        {savedVersion !== null && !dirty ? (
          <p className={styles.savedNotice} role="status">
            Saved as version {savedVersion.version}. Earlier versions stay immutable.
          </p>
        ) : null}

        <div className={styles.workspace}>
          <section className={styles.editorPanel} aria-label="Scenario YAML editor">
            <div className={styles.panelHeader}>
              <label htmlFor="scenario-yaml" className={styles.panelTitle}>
                Scenario YAML
              </label>
              <div className={styles.panelTools}>
                <Button size="sm" variant="secondary" onClick={() => void copyYaml()}>
                  Copy YAML
                </Button>
                <span className={cx(styles.byteCount, overByteLimit && styles.byteCountOver)}>
                  {integerFormatter.format(byteCount)} / {integerFormatter.format(MAX_YAML_BYTES)}{" "}
                  bytes
                </span>
              </div>
            </div>
            <textarea
              id="scenario-yaml"
              ref={textareaRef}
              className={cx(styles.textarea, !canWrite && styles.textareaReadOnly)}
              value={yaml}
              onChange={handleYamlChange}
              onKeyDown={handleYamlKeyDown}
              readOnly={!canWrite}
              spellCheck={false}
              autoCapitalize="off"
              autoCorrect="off"
              wrap="off"
              aria-describedby="scenario-yaml-hint"
              aria-invalid={(!overByteLimit && validation && !validation.valid) || undefined}
            />
            <div className={styles.panelFooter}>
              <span id="scenario-yaml-hint" className={styles.footerHint}>
                Nothing is executed here. Python predicate checks run only in your local replay.
              </span>
              <span role="status">{copyNotice ?? "Tab indents · Ctrl+S to save"}</span>
            </div>
          </section>

          <aside className={styles.sidebar} aria-label="Scenario details">
            <section className={styles.card} aria-label="Scenario validation">
              <div className={styles.cardHead}>
                <h2 className={styles.cardTitle}>Validation</h2>
                {!canWrite ? (
                  <Badge tone="warning">Read-only</Badge>
                ) : yaml.length === 0 ? (
                  <Badge tone="neutral">Empty</Badge>
                ) : overByteLimit ? (
                  <Badge tone="danger" dot>
                    Too large
                  </Badge>
                ) : validationChecking ? (
                  <div className={styles.checkingRow} role="status">
                    <span className={styles.checkingDot} aria-hidden="true" />
                    Checking
                  </div>
                ) : validationQuery.isError ? (
                  <Badge tone="danger" dot>
                    Request failed
                  </Badge>
                ) : validation?.valid ? (
                  <Badge tone="success" dot>
                    Valid
                  </Badge>
                ) : validation ? (
                  <Badge tone="danger" dot>
                    Invalid
                  </Badge>
                ) : (
                  <Badge tone="neutral">Waiting</Badge>
                )}
              </div>

              {!canWrite ? (
                <p className={styles.statusMessage}>
                  This project grants you read-only access. The YAML stays runnable, and members and
                  owners can validate and save new versions.
                </p>
              ) : yaml.length === 0 ? (
                <p className={styles.statusMessage}>
                  Paste or write scenario YAML to validate it. Save is enabled once it is valid.
                </p>
              ) : overByteLimit ? (
                <>
                  <p className={styles.statusMessage}>
                    This YAML is larger than the editor limit. Shorten it before saving.
                  </p>
                  <ul className={styles.errorList}>
                    <li className={styles.errorItem}>
                      <span className={styles.errorLocation}>document</span>
                      <span className={styles.errorMessage}>
                        YAML is {integerFormatter.format(byteCount)} bytes; the limit is{" "}
                        {integerFormatter.format(MAX_YAML_BYTES)} bytes.
                      </span>
                    </li>
                  </ul>
                </>
              ) : validationChecking ? (
                <p className={styles.statusMessage}>Validating YAML and computing the summary…</p>
              ) : validationQuery.isError ? (
                <>
                  <p className={styles.statusMessage}>
                    {errorDetail(
                      validationQuery.error,
                      "Something went wrong while validating. Retry in a moment.",
                    )}
                  </p>
                  {validationQuery.error instanceof ApiError && validationQuery.error.requestId ? (
                    <p className={shared.errorDetail}>Request {validationQuery.error.requestId}</p>
                  ) : null}
                  <div className={styles.cardActions}>
                    <Button
                      size="sm"
                      variant="secondary"
                      loading={validationQuery.isFetching}
                      onClick={() => void validationQuery.refetch()}
                    >
                      Retry validation
                    </Button>
                  </div>
                </>
              ) : validation?.valid && validation.summary ? (
                <>
                  <p className={styles.summaryName}>{validation.summary.name}</p>
                  {validation.summary.description ? (
                    <p className={styles.statusMessage}>{validation.summary.description}</p>
                  ) : null}
                  <div className={styles.summaryGrid}>
                    <div className={styles.summaryStat}>
                      <span className={styles.summaryLabel}>User turns</span>
                      <span className={styles.summaryValue}>{validation.summary.user_turns}</span>
                    </div>
                    <div className={styles.summaryStat}>
                      <span className={styles.summaryLabel}>Checks</span>
                      <span className={styles.summaryValue}>{validation.summary.checks}</span>
                    </div>
                    <div className={styles.summaryStat}>
                      <span className={styles.summaryLabel}>Recorded</span>
                      <span className={styles.summaryValue}>
                        {validation.summary.recorded_calls}
                      </span>
                    </div>
                  </div>
                  <div className={styles.metaBlock}>
                    <span className={styles.metaLabel}>Tags</span>
                    {validation.summary.tags.length > 0 ? (
                      <div className={styles.badgeRow}>
                        {validation.summary.tags.map((name) => (
                          <Badge key={name} tone="neutral">
                            {name}
                          </Badge>
                        ))}
                      </div>
                    ) : (
                      <span className={styles.mutedText}>No tags</span>
                    )}
                  </div>
                  <div className={styles.metaBlock}>
                    <span className={styles.metaLabel}>Read tools</span>
                    {validation.summary.read_tools.length > 0 ? (
                      <div className={styles.badgeRow}>
                        {validation.summary.read_tools.map((name) => (
                          <Badge key={name} tone="neutral" mono>
                            {name}
                          </Badge>
                        ))}
                      </div>
                    ) : (
                      <span className={styles.mutedText}>None declared</span>
                    )}
                  </div>
                  <div className={styles.metaBlock}>
                    <span className={styles.metaLabel}>Write tools</span>
                    {validation.summary.write_tools.length > 0 ? (
                      <div className={styles.badgeRow}>
                        {validation.summary.write_tools.map((name) => (
                          <Badge key={name} tone="neutral" mono>
                            {name}
                          </Badge>
                        ))}
                      </div>
                    ) : (
                      <span className={styles.mutedText}>None declared</span>
                    )}
                  </div>
                </>
              ) : validation ? (
                <>
                  <p className={styles.statusMessage}>
                    {validation.message ??
                      "The scenario failed validation. See errors for details."}
                  </p>
                  {validation.errors.length > 0 ? (
                    <ul className={styles.errorList}>
                      {validation.errors.map((issue, index) => (
                        <li key={`${issue.location}-${String(index)}`} className={styles.errorItem}>
                          <span className={styles.errorLocation}>
                            {issue.location || "scenario"}
                          </span>
                          <span className={styles.errorMessage}>{issue.message}</span>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  <p className={styles.mutedText}>{KIND_LABELS[validation.kind]}</p>
                </>
              ) : (
                <p className={styles.statusMessage}>Validating YAML and computing the summary…</p>
              )}
            </section>

            <section className={styles.card} aria-label="Version history">
              <div className={styles.cardHead}>
                <h2 className={styles.cardTitle}>Version history</h2>
                <span className={styles.cardMeta}>
                  {mode === "new"
                    ? "v1 on save"
                    : versionsLoading && orderedVersions.length === 0
                      ? "Loading"
                      : pluralize(orderedVersions.length, "version")}
                </span>
              </div>
              {mode === "new" ? (
                <p className={styles.statusMessage}>
                  A scenario and its first immutable version are created when you save.
                </p>
              ) : versionsLoading && orderedVersions.length === 0 ? (
                <p className={styles.statusMessage}>Loading saved versions…</p>
              ) : versionsError && orderedVersions.length === 0 ? (
                <>
                  <p className={styles.statusMessage}>Couldn't load version history.</p>
                  <div className={styles.cardActions}>
                    <Button size="sm" variant="secondary" onClick={onRetryVersions}>
                      Retry versions
                    </Button>
                  </div>
                </>
              ) : orderedVersions.length === 0 ? (
                <p className={styles.statusMessage}>No versions saved yet.</p>
              ) : (
                <ol className={styles.versionList}>
                  {orderedVersions.map((version) => (
                    <li key={version.version} className={styles.versionItem}>
                      <div className={styles.versionRow}>
                        <span className={styles.versionNumber}>v{version.version}</span>
                        {version.version === newestKnownVersion ? (
                          <Badge tone="neutral">Latest</Badge>
                        ) : null}
                      </div>
                      <span className={styles.versionMeta}>
                        {formatTimestamp(version.created_at)}
                      </span>
                      {version.source_trace_id ? (
                        <span className={styles.versionSource}>
                          from trace {shortId(version.source_trace_id)}
                        </span>
                      ) : null}
                    </li>
                  ))}
                </ol>
              )}
            </section>
          </aside>
        </div>
      </div>
      <Dialog
        open={blocker.state === "blocked"}
        onOpenChange={(open) => {
          if (!open) stayOnPage();
        }}
        title="Discard unsaved changes?"
        description="Your edits are not saved as a new version. Leaving this page will discard them."
        footer={
          <>
            <Button size="sm" variant="secondary" onClick={stayOnPage}>
              Stay on page
            </Button>
            <Button size="sm" variant="danger" onClick={discardChanges}>
              Discard changes
            </Button>
          </>
        }
      />
    </>
  );
}

export default function ScenarioEditorPage() {
  const navigate = useNavigate();
  const { scenarioId } = useParams<{ scenarioId: string }>();
  const isNew = scenarioId === undefined;

  const scenarioQuery = useQuery({
    queryKey: ["scenario", scenarioId],
    queryFn: ({ signal }) => getScenario(scenarioId ?? "", signal),
    enabled: !isNew && Boolean(scenarioId),
  });

  const versionsQuery = useQuery({
    queryKey: ["scenario-versions", scenarioId],
    queryFn: ({ signal }) => listScenarioVersions(scenarioId ?? "", signal),
    enabled: !isNew && Boolean(scenarioId),
  });

  if (isNew) {
    return (
      <ScenarioEditor
        key="new"
        mode="new"
        initialYaml={STARTER_YAML}
        versions={[]}
        versionsLoading={false}
        versionsError={false}
        onRetryVersions={() => undefined}
      />
    );
  }

  if (scenarioQuery.isPending) {
    return <EditorSkeleton />;
  }

  if (scenarioQuery.isError || scenarioQuery.data === undefined) {
    const error = scenarioQuery.error;
    const isNotFound = error instanceof ApiError && error.status === 404;
    const authFailed = error instanceof ApiError && error.status === 401;
    const title = isNotFound
      ? "Scenario not found"
      : authFailed
        ? "Session expired"
        : "Couldn't load this scenario";
    const detail = isNotFound
      ? "This scenario does not exist in the connected project, or the id is wrong."
      : errorDetail(error, "Something went wrong while loading the scenario. Retry in a moment.");
    return (
      <div className={shared.page}>
        <div className={styles.crumbs}>
          <Link to="/scenarios" className={shared.backLink}>
            Scenarios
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
              <Button size="sm" onClick={() => navigate("/scenarios")}>
                Back to scenarios
              </Button>
            ) : (
              <Button
                size="sm"
                loading={scenarioQuery.isFetching}
                onClick={() => void scenarioQuery.refetch()}
              >
                Retry
              </Button>
            )}
          </div>
        </div>
      </div>
    );
  }

  const scenario = scenarioQuery.data;
  return (
    <ScenarioEditor
      key={scenario.id}
      mode="edit"
      initialYaml={scenario.version.yaml}
      scenario={scenario}
      versions={versionsQuery.data?.items ?? []}
      versionsLoading={versionsQuery.isPending}
      versionsError={versionsQuery.isError}
      onRetryVersions={() => void versionsQuery.refetch()}
    />
  );
}
