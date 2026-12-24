import { useMutation, useQuery, useQueryClient, useInfiniteQuery } from "@tanstack/react-query";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

import { ApiError } from "../api/client";
import {
  addMember,
  deleteProviderSecret,
  getProjectSettings,
  listAuditEvents,
  listMembers,
  listProviderSecrets,
  purgeProjectRetention,
  putProviderSecret,
  removeMember,
  updateMemberRole,
  updateProjectSettings,
} from "../api/project";
import type {
  AuditEvent,
  ProjectMember,
  ProjectSettings,
  ProjectSettingsUpdate,
  ProviderName,
  ProviderSecret,
  RetentionPurgeReport,
  Role,
} from "../api/types";
import {
  Badge,
  Button,
  Dialog,
  DropdownMenu,
  DropdownTrigger,
  Field,
  Input,
  Table,
  TBody,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  Td,
  Th,
  THead,
  Tr,
} from "../design";
import { useAuth } from "../lib/auth";
import { formatCost, formatTimestamp, formatTimestampParts, shortId } from "../lib/format";
import shared from "../styles/console.module.css";
import styles from "./SettingsPage.module.css";

const TABS = ["general", "spend", "members", "secrets", "audit"] as const;
type SettingsTab = (typeof TABS)[number];

const ROLE_LABELS: Record<Role, string> = {
  owner: "Owner",
  member: "Member",
  viewer: "Viewer",
};

const ROLE_TONES: Record<Role, "accent" | "neutral" | "warning"> = {
  owner: "accent",
  member: "neutral",
  viewer: "warning",
};

const MEMBER_ROLE_ITEMS: { id: Role; label: string }[] = [
  { id: "viewer", label: "Viewer · read scenarios and history" },
  { id: "member", label: "Member · author scenarios and runs" },
  { id: "owner", label: "Owner · manage settings and access" },
];

const PROVIDERS: { id: ProviderName; label: string }[] = [
  { id: "anthropic", label: "Anthropic" },
  { id: "openai", label: "OpenAI" },
];

function isSettingsTab(value: string | null): value is SettingsTab {
  return value !== null && (TABS as readonly string[]).includes(value);
}

function errorText(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.detail;
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function parseOptionalNumber(
  raw: string,
  options: { min: number; max: number; integer: boolean; label: string },
): { ok: true; value: number | null } | { ok: false; message: string } {
  const trimmed = raw.trim();
  if (!trimmed) return { ok: true, value: null };
  const value = Number(trimmed);
  if (!Number.isFinite(value) || value < options.min || value > options.max) {
    return {
      ok: false,
      message: `${options.label} must be between ${String(options.min)} and ${String(options.max)}.`,
    };
  }
  if (options.integer && !Number.isInteger(value)) {
    return { ok: false, message: `${options.label} must be a whole number.` };
  }
  return { ok: true, value };
}

function formatFieldValue(value: number | null, suffix = ""): string {
  return value === null ? "" : `${String(value)}${suffix}`;
}

function SettingsStatePanel({
  title,
  copy,
  children,
}: {
  title: string;
  copy: string;
  children?: ReactNode;
}) {
  return (
    <div className={shared.statePanel} role="status">
      <h2 className={shared.stateTitle}>{title}</h2>
      <p className={shared.stateCopy}>{copy}</p>
      {children ? <div className={shared.stateActions}>{children}</div> : null}
    </div>
  );
}

function Feedback({ notice, error }: { notice: string | null; error: string | null }) {
  if (!notice && !error) return null;
  return (
    <div className={styles.feedbackStack}>
      {notice ? (
        <p className={styles.feedbackSuccess} role="status">
          {notice}
        </p>
      ) : null}
      {error ? (
        <p className={styles.feedbackError} role="alert">
          {error}
        </p>
      ) : null}
    </div>
  );
}

function GeneralTab({
  settings,
  onSettingsUpdated,
}: {
  settings: ProjectSettings;
  onSettingsUpdated: (settings: ProjectSettings) => void;
}) {
  const queryClient = useQueryClient();
  const { project } = settings;
  const [retentionInput, setRetentionInput] = useState(formatFieldValue(project.retention_days));
  const [retentionError, setRetentionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [purgeOpen, setPurgeOpen] = useState(false);
  const [report, setReport] = useState<RetentionPurgeReport | null>(null);

  useEffect(() => {
    setRetentionInput(formatFieldValue(project.retention_days));
  }, [project.retention_days]);

  const retentionMutation = useMutation({
    mutationFn: (retentionDays: number | null) =>
      updateProjectSettings({ retention_days: retentionDays }),
    onSuccess: (updated) => {
      setRetentionInput(formatFieldValue(updated.project.retention_days));
      setNotice("Retention window saved.");
      setActionError(null);
      onSettingsUpdated(updated);
    },
    onError: (error) => {
      setNotice(null);
      setActionError(errorText(error, "Could not save retention settings."));
    },
  });

  const purgeMutation = useMutation({
    mutationFn: () => purgeProjectRetention(),
    onSuccess: (result) => {
      setReport(result);
      setPurgeOpen(false);
      setNotice("Expired data purged.");
      setActionError(null);
      void queryClient.invalidateQueries();
    },
    onError: (error) => {
      setPurgeOpen(false);
      setNotice(null);
      setActionError(errorText(error, "Could not purge expired data."));
    },
  });

  function handleRetentionSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const parsed = parseOptionalNumber(retentionInput, {
      min: 1,
      max: 3650,
      integer: true,
      label: "Retention days",
    });
    if (!parsed.ok) {
      setRetentionError(parsed.message);
      return;
    }
    setRetentionError(null);
    retentionMutation.mutate(parsed.value);
  }

  const overrideText =
    project.retention_days === null
      ? "No project override"
      : `${String(project.retention_days)} day override`;

  return (
    <div className={styles.panelStack}>
      <section className={styles.card} aria-labelledby="settings-project-heading">
        <div className={styles.cardHeader}>
          <div>
            <h2 id="settings-project-heading" className={styles.cardTitle}>
              Project
            </h2>
            <p className={styles.cardCopy}>
              Identity and lifecycle for the project this console is scoped to.
            </p>
          </div>
          <Badge tone={project.kill_switch ? "danger" : "neutral"} dot>
            {project.kill_switch ? "Kill switch on" : "Replays enabled"}
          </Badge>
        </div>
        <dl className={styles.factGrid}>
          <div className={styles.fact}>
            <dt>Name</dt>
            <dd>{project.name}</dd>
          </div>
          <div className={styles.fact}>
            <dt>Slug</dt>
            <dd className="bv-mono">{project.slug}</dd>
          </div>
          <div className={styles.fact}>
            <dt>Project ID</dt>
            <dd className="bv-mono">{project.id}</dd>
          </div>
          <div className={styles.fact}>
            <dt>Created</dt>
            <dd>{formatTimestamp(project.created_at)}</dd>
          </div>
          <div className={styles.fact}>
            <dt>Last updated</dt>
            <dd>{formatTimestamp(project.updated_at)}</dd>
          </div>
        </dl>
      </section>

      <Feedback notice={notice} error={actionError} />

      <section className={styles.card} aria-labelledby="settings-retention-heading">
        <div className={styles.cardHeader}>
          <div>
            <h2 id="settings-retention-heading" className={styles.cardTitle}>
              Data retention
            </h2>
            <p className={styles.cardCopy}>
              Traces, runs and idempotency keys older than the effective window are removed by a
              project-scoped retention purge. Scenarios and provider credentials are kept.
            </p>
          </div>
        </div>
        <div className={styles.statGrid}>
          <div className={styles.statCard}>
            <span className={styles.statLabel}>Effective window</span>
            <span className={styles.statValue}>{settings.effective_retention_days} days</span>
            <span className={styles.statHint}>Applied to every purge for this project.</span>
          </div>
          <div className={styles.statCard}>
            <span className={styles.statLabel}>Project override</span>
            <span className={styles.statValue}>{project.retention_days ?? "Default"}</span>
            <span className={styles.statHint}>{overrideText}.</span>
          </div>
        </div>
        <form className={styles.formRow} onSubmit={handleRetentionSubmit} noValidate>
          <Field
            label="Retention days"
            hint="1-3650 days. Leave empty to inherit the server default."
            error={retentionError ?? undefined}
          >
            {({ id, describedBy, invalid }) => (
              <Input
                id={id}
                aria-describedby={describedBy}
                aria-invalid={invalid || undefined}
                inputMode="numeric"
                placeholder={`Server default (${String(settings.effective_retention_days)})`}
                value={retentionInput}
                onChange={(event) => setRetentionInput(event.target.value)}
              />
            )}
          </Field>
          <div className={styles.formActions}>
            <Button type="submit" variant="primary" loading={retentionMutation.isPending}>
              Save retention
            </Button>
          </div>
        </form>
      </section>

      <section className={styles.card} aria-labelledby="settings-purge-heading">
        <div className={styles.cardHeader}>
          <div>
            <h2 id="settings-purge-heading" className={styles.cardTitle}>
              Purge expired data
            </h2>
            <p className={styles.cardCopy}>
              Run a project-scoped retention purge now. Traces, runs and idempotency keys older than
              the effective window are permanently deleted. Global audit and session cleanup is not
              part of this action.
            </p>
          </div>
          <Button variant="danger" onClick={() => setPurgeOpen(true)}>
            Purge expired data
          </Button>
        </div>
        {report ? (
          <div className={styles.reportBox} role="region" aria-label="Latest purge report">
            <p className={styles.reportTitle}>Latest project purge</p>
            <dl className={styles.reportGrid}>
              <div>
                <dt>Traces deleted</dt>
                <dd>{report.traces_deleted}</dd>
              </div>
              <div>
                <dt>Runs deleted</dt>
                <dd>{report.runs_deleted}</dd>
              </div>
              <div>
                <dt>Idempotency keys deleted</dt>
                <dd>{report.idempotency_keys_deleted}</dd>
              </div>
            </dl>
          </div>
        ) : null}
      </section>

      <Dialog
        open={purgeOpen}
        onOpenChange={setPurgeOpen}
        title="Purge expired data now?"
        description={`Traces, runs and idempotency keys for ${project.name} older than ${String(settings.effective_retention_days)} days will be permanently deleted. This cannot be undone.`}
        footer={
          <>
            <Button variant="ghost" onClick={() => setPurgeOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={purgeMutation.isPending}
              onClick={() => purgeMutation.mutate()}
            >
              Purge expired data
            </Button>
          </>
        }
      />
    </div>
  );
}

function SpendTab({
  settings,
  onSettingsUpdated,
}: {
  settings: ProjectSettings;
  onSettingsUpdated: (settings: ProjectSettings) => void;
}) {
  const { project } = settings;
  const [budgetInput, setBudgetInput] = useState(formatFieldValue(project.monthly_budget_usd));
  const [runCapInput, setRunCapInput] = useState(formatFieldValue(project.max_cost_per_run_usd));
  const [concurrencyInput, setConcurrencyInput] = useState(
    formatFieldValue(project.max_concurrent_runs),
  );
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [killSwitchOpen, setKillSwitchOpen] = useState(false);

  useEffect(() => {
    setBudgetInput(formatFieldValue(project.monthly_budget_usd));
    setRunCapInput(formatFieldValue(project.max_cost_per_run_usd));
    setConcurrencyInput(formatFieldValue(project.max_concurrent_runs));
  }, [project.monthly_budget_usd, project.max_cost_per_run_usd, project.max_concurrent_runs]);

  const killSwitchMutation = useMutation({
    mutationFn: (enabled: boolean) => updateProjectSettings({ kill_switch: enabled }),
    onSuccess: (updated) => {
      setKillSwitchOpen(false);
      setNotice(
        updated.project.kill_switch
          ? "Kill switch enabled. New replay uploads are blocked."
          : "Kill switch turned off. Replays are enabled.",
      );
      setActionError(null);
      onSettingsUpdated(updated);
    },
    onError: (error) => {
      setKillSwitchOpen(false);
      setNotice(null);
      setActionError(errorText(error, "Could not change the kill switch."));
    },
  });

  const limitsMutation = useMutation({
    mutationFn: (payload: ProjectSettingsUpdate) => updateProjectSettings(payload),
    onSuccess: (updated) => {
      setBudgetInput(formatFieldValue(updated.project.monthly_budget_usd));
      setRunCapInput(formatFieldValue(updated.project.max_cost_per_run_usd));
      setConcurrencyInput(formatFieldValue(updated.project.max_concurrent_runs));
      setNotice("Spend controls saved.");
      setActionError(null);
      setFieldErrors({});
      onSettingsUpdated(updated);
    },
    onError: (error) => {
      setNotice(null);
      setActionError(errorText(error, "Could not save spend controls."));
    },
  });

  function handleLimitsSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const budget = parseOptionalNumber(budgetInput, {
      min: 0,
      max: 1_000_000,
      integer: false,
      label: "Monthly budget",
    });
    const runCap = parseOptionalNumber(runCapInput, {
      min: 0,
      max: 1_000_000,
      integer: false,
      label: "Max cost per run",
    });
    const concurrency = parseOptionalNumber(concurrencyInput, {
      min: 1,
      max: 1000,
      integer: true,
      label: "Max concurrent runs",
    });
    const errors: Record<string, string> = {};
    if (!budget.ok) errors.budget = budget.message;
    if (!runCap.ok) errors.runCap = runCap.message;
    if (!concurrency.ok) errors.concurrency = concurrency.message;
    setFieldErrors(errors);
    if (!budget.ok || !runCap.ok || !concurrency.ok) return;
    limitsMutation.mutate({
      monthly_budget_usd: budget.value,
      max_cost_per_run_usd: runCap.value,
      max_concurrent_runs: concurrency.value,
    });
  }

  const budget = project.monthly_budget_usd;
  const spend = settings.month_to_date_spend_usd;
  const overBudget = budget !== null && budget > 0 && spend >= budget;
  const spendPercent =
    budget !== null && budget > 0 ? Math.min(100, Math.round((spend / budget) * 1000) / 10) : null;

  return (
    <div className={styles.panelStack}>
      <Feedback notice={notice} error={actionError} />

      <section
        className={`${styles.card} ${project.kill_switch ? styles.cardDanger : ""}`}
        aria-labelledby="settings-kill-heading"
      >
        <div className={styles.cardHeader}>
          <div>
            <h2 id="settings-kill-heading" className={styles.cardTitle}>
              Kill switch
            </h2>
            <p className={styles.cardCopy}>
              When enabled, new replay uploads are rejected immediately. Existing history stays
              readable and nothing is deleted.
            </p>
          </div>
          <Badge tone={project.kill_switch ? "danger" : "success"} dot>
            {project.kill_switch ? "Engaged" : "Standby"}
          </Badge>
        </div>
        <div className={styles.actionRow}>
          {project.kill_switch ? (
            <Button
              variant="secondary"
              loading={killSwitchMutation.isPending}
              onClick={() => killSwitchMutation.mutate(false)}
            >
              Turn off kill switch
            </Button>
          ) : (
            <Button variant="danger" onClick={() => setKillSwitchOpen(true)}>
              Enable kill switch
            </Button>
          )}
          <span className={styles.actionHint}>
            {project.kill_switch
              ? "Replay ingest is currently blocked for every API key in this project."
              : "Owners can stop spend immediately if a run starts looping or burning budget."}
          </span>
        </div>
      </section>

      <section className={styles.card} aria-labelledby="settings-spend-heading">
        <div className={styles.cardHeader}>
          <div>
            <h2 id="settings-spend-heading" className={styles.cardTitle}>
              Month-to-date spend
            </h2>
            <p className={styles.cardCopy}>
              Accepted replay uploads are priced from the cost_usd reported in each run item. Costs
              are client-reported, not metered from provider invoices.
            </p>
          </div>
        </div>
        <div className={styles.statGrid}>
          <div className={styles.statCard}>
            <span className={styles.statLabel}>Spend this month</span>
            <span className={`${styles.statValue} ${overBudget ? styles.statDanger : ""}`}>
              {formatCost(spend)}
            </span>
            <span className={styles.statHint}>
              {budget === null
                ? "No project monthly budget is set."
                : `of ${formatCost(budget)} monthly budget${
                    spendPercent === null ? "" : ` · ${String(spendPercent)}% used`
                  }`}
            </span>
          </div>
          <div className={styles.statCard}>
            <span className={styles.statLabel}>Effective concurrency</span>
            <span className={styles.statValue}>{settings.effective_max_concurrent_runs}</span>
            <span className={styles.statHint}>
              {project.max_concurrent_runs === null
                ? "Inherited from the server default."
                : "Project override, enforced while run uploads are in flight."}
            </span>
          </div>
        </div>
      </section>

      <section className={styles.card} aria-labelledby="settings-limits-heading">
        <div className={styles.cardHeader}>
          <div>
            <h2 id="settings-limits-heading" className={styles.cardTitle}>
              Spend limits
            </h2>
            <p className={styles.cardCopy}>
              Leave a field empty to clear the project override and fall back to the server default
              or no limit.
            </p>
          </div>
        </div>
        <form className={styles.formStack} onSubmit={handleLimitsSubmit} noValidate>
          <div className={styles.formGrid}>
            <Field
              label="Monthly budget (USD)"
              hint="Reject new uploads once month-to-date spend reaches this amount."
              error={fieldErrors.budget}
            >
              {({ id, describedBy, invalid }) => (
                <Input
                  id={id}
                  aria-describedby={describedBy}
                  aria-invalid={invalid || undefined}
                  inputMode="decimal"
                  placeholder="No project limit"
                  value={budgetInput}
                  onChange={(event) => setBudgetInput(event.target.value)}
                />
              )}
            </Field>
            <Field
              label="Max cost per run (USD)"
              hint="Reject any single run whose reported cost exceeds this cap."
              error={fieldErrors.runCap}
            >
              {({ id, describedBy, invalid }) => (
                <Input
                  id={id}
                  aria-describedby={describedBy}
                  aria-invalid={invalid || undefined}
                  inputMode="decimal"
                  placeholder="No project limit"
                  value={runCapInput}
                  onChange={(event) => setRunCapInput(event.target.value)}
                />
              )}
            </Field>
            <Field
              label="Max concurrent runs"
              hint="1-1000. Leave empty to inherit the server default."
              error={fieldErrors.concurrency}
            >
              {({ id, describedBy, invalid }) => (
                <Input
                  id={id}
                  aria-describedby={describedBy}
                  aria-invalid={invalid || undefined}
                  inputMode="numeric"
                  placeholder={`Server default (${String(settings.effective_max_concurrent_runs)})`}
                  value={concurrencyInput}
                  onChange={(event) => setConcurrencyInput(event.target.value)}
                />
              )}
            </Field>
          </div>
          <div className={styles.formActions}>
            <Button type="submit" variant="primary" loading={limitsMutation.isPending}>
              Save spend controls
            </Button>
          </div>
        </form>
      </section>

      <Dialog
        open={killSwitchOpen}
        onOpenChange={setKillSwitchOpen}
        title="Enable the kill switch?"
        description="Every new replay upload for this project will be rejected until an owner turns the kill switch off."
        footer={
          <>
            <Button variant="ghost" onClick={() => setKillSwitchOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={killSwitchMutation.isPending}
              onClick={() => killSwitchMutation.mutate(true)}
            >
              Enable kill switch
            </Button>
          </>
        }
      />
    </div>
  );
}

function MembersTab() {
  const queryClient = useQueryClient();
  const { user, refreshSession } = useAuth();
  const [newEmail, setNewEmail] = useState("");
  const [newRole, setNewRole] = useState<Role>("member");
  const [emailError, setEmailError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [removeTarget, setRemoveTarget] = useState<ProjectMember | null>(null);

  const membersQuery = useQuery({
    queryKey: ["project-members"],
    queryFn: ({ signal }) => listMembers(signal),
  });

  function invalidate() {
    void queryClient.invalidateQueries({ queryKey: ["project-members"] });
    void queryClient.invalidateQueries({ queryKey: ["project-audit"] });
  }

  const addMutation = useMutation({
    mutationFn: ({ email, role }: { email: string; role: Role }) => addMember(email, role),
    onSuccess: (member) => {
      setNewEmail("");
      setEmailError(null);
      setNotice(`${member.email} added as ${ROLE_LABELS[member.role]}.`);
      setActionError(null);
      invalidate();
    },
    onError: (error) => {
      setNotice(null);
      setActionError(errorText(error, "Could not add that member."));
    },
  });

  const roleMutation = useMutation({
    mutationFn: async ({
      member,
      role,
    }: {
      member: ProjectMember;
      role: Role;
    }): Promise<string> => {
      const updated = await updateMemberRole(member.user_id, role);
      if (member.user_id === user?.id) {
        await refreshSession();
      }
      return `${updated.email} is now ${ROLE_LABELS[updated.role]}.`;
    },
    onSuccess: (message) => {
      setNotice(message);
      setActionError(null);
      invalidate();
    },
    onError: (error) => {
      setNotice(null);
      setActionError(errorText(error, "Could not change that member's role."));
    },
  });

  const removeMutation = useMutation({
    mutationFn: async (member: ProjectMember): Promise<string> => {
      await removeMember(member.user_id);
      if (member.user_id === user?.id) {
        await refreshSession();
      }
      return `${member.email} was removed from this project.`;
    },
    onSuccess: (message) => {
      setRemoveTarget(null);
      setNotice(message);
      setActionError(null);
      invalidate();
    },
    onError: (error) => {
      setRemoveTarget(null);
      setNotice(null);
      setActionError(errorText(error, "Could not remove that member."));
    },
  });

  function handleAddSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const email = newEmail.trim();
    if (!email) {
      setEmailError("Enter the email of an existing Blackvariant user.");
      return;
    }
    setEmailError(null);
    addMutation.mutate({ email, role: newRole });
  }

  const busy = addMutation.isPending || roleMutation.isPending || removeMutation.isPending;

  return (
    <div className={styles.panelStack}>
      <Feedback notice={notice} error={actionError} />

      <section className={styles.card} aria-labelledby="settings-members-heading">
        <div className={styles.cardHeader}>
          <div>
            <h2 id="settings-members-heading" className={styles.cardTitle}>
              Members
            </h2>
            <p className={styles.cardCopy}>
              Viewers can read runs, scenarios and trends. Members can author scenarios and replay
              runs. Owners manage the project and access.
            </p>
          </div>
        </div>

        <form className={styles.addMemberForm} onSubmit={handleAddSubmit} noValidate>
          <Field
            label="Email"
            hint="The person needs an existing Blackvariant account."
            error={emailError ?? undefined}
          >
            {({ id, describedBy, invalid }) => (
              <Input
                id={id}
                type="email"
                autoComplete="off"
                aria-describedby={describedBy}
                aria-invalid={invalid || undefined}
                placeholder="teammate@example.com"
                value={newEmail}
                onChange={(event) => setNewEmail(event.target.value)}
              />
            )}
          </Field>
          <div className={styles.roleField}>
            <span className={styles.fieldLabel}>Role</span>
            <DropdownMenu
              trigger={
                <DropdownTrigger aria-label="Role for new member">
                  {ROLE_LABELS[newRole]}
                </DropdownTrigger>
              }
              items={MEMBER_ROLE_ITEMS.map((item) => ({
                id: item.id,
                label: item.label,
                onSelect: () => setNewRole(item.id),
              }))}
              selectionMode="radio"
              selectedId={newRole}
            />
          </div>
          <div className={styles.formActions}>
            <Button type="submit" variant="primary" loading={addMutation.isPending}>
              Add member
            </Button>
          </div>
        </form>

        {membersQuery.isPending ? (
          <p className={styles.loadingLine} role="status">
            Loading members…
          </p>
        ) : membersQuery.isError ? (
          <div className={styles.inlineError} role="alert">
            <span>{errorText(membersQuery.error, "Could not load members.")}</span>
            <Button size="sm" onClick={() => void membersQuery.refetch()}>
              Retry
            </Button>
          </div>
        ) : membersQuery.data.items.length === 0 ? (
          <p className={styles.emptyLine}>This project has no members yet.</p>
        ) : (
          <Table label="Project members">
            <THead>
              <Tr>
                <Th>Member</Th>
                <Th>Role</Th>
                <Th>Added</Th>
                <Th align="right">Actions</Th>
              </Tr>
            </THead>
            <TBody>
              {membersQuery.data.items.map((member) => {
                const isSelf = member.user_id === user?.id;
                return (
                  <Tr key={member.user_id}>
                    <Td>
                      <div className={shared.cellStack}>
                        <span className={styles.memberName}>
                          {member.name}
                          {isSelf ? <span className={styles.selfTag}> (you)</span> : null}
                        </span>
                        <span className={shared.cellSecondary}>{member.email}</span>
                      </div>
                    </Td>
                    <Td>
                      <Badge tone={ROLE_TONES[member.role]} dot>
                        {ROLE_LABELS[member.role]}
                      </Badge>
                    </Td>
                    <Td>
                      <span className={shared.timestampDate}>
                        {formatTimestamp(member.created_at)}
                      </span>
                    </Td>
                    <Td align="right">
                      <div className={styles.rowActions}>
                        <DropdownMenu
                          trigger={
                            <DropdownTrigger
                              className={shared.sortTrigger}
                              aria-label={`Change role for ${member.email}`}
                              disabled={busy}
                            >
                              {ROLE_LABELS[member.role]}
                            </DropdownTrigger>
                          }
                          items={MEMBER_ROLE_ITEMS.map((item) => ({
                            id: item.id,
                            label: item.label,
                            disabled: item.id === member.role || busy,
                            onSelect: () => roleMutation.mutate({ member, role: item.id }),
                          }))}
                          selectionMode="radio"
                          selectedId={member.role}
                          align="end"
                        />
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={busy}
                          onClick={() => setRemoveTarget(member)}
                          aria-label={`Remove ${member.email}`}
                        >
                          Remove
                        </Button>
                      </div>
                    </Td>
                  </Tr>
                );
              })}
            </TBody>
          </Table>
        )}
      </section>

      <Dialog
        open={removeTarget !== null}
        onOpenChange={(open) => {
          if (!open) setRemoveTarget(null);
        }}
        title="Remove member?"
        description={
          removeTarget
            ? `${removeTarget.email} will lose access to this project immediately. Their runs and audit history stay intact.`
            : undefined
        }
        footer={
          <>
            <Button variant="ghost" onClick={() => setRemoveTarget(null)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={removeMutation.isPending}
              onClick={() => {
                if (removeTarget) removeMutation.mutate(removeTarget);
              }}
            >
              Remove member
            </Button>
          </>
        }
      />
    </div>
  );
}

function SecretsTab() {
  const queryClient = useQueryClient();
  const [provider, setProvider] = useState<ProviderName>("anthropic");
  const [labelInput, setLabelInput] = useState("");
  const [secretInput, setSecretInput] = useState("");
  const [labelError, setLabelError] = useState<string | null>(null);
  const [secretError, setSecretError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<ProviderName | null>(null);

  const secretsQuery = useQuery({
    queryKey: ["provider-secrets"],
    queryFn: ({ signal }) => listProviderSecrets(signal),
  });

  function invalidate() {
    void queryClient.invalidateQueries({ queryKey: ["provider-secrets"] });
    void queryClient.invalidateQueries({ queryKey: ["project-audit"] });
  }

  const saveMutation = useMutation({
    mutationFn: ({
      target,
      label,
      secret,
    }: {
      target: ProviderName;
      label: string;
      secret: string;
    }) => putProviderSecret(target, label, secret),
    onSuccess: (saved) => {
      setSecretInput("");
      setLabelInput(saved.label);
      setSecretError(null);
      setNotice(`${saved.label} saved as key version ${String(saved.key_version)}.`);
      setActionError(null);
      invalidate();
    },
    onError: (error) => {
      setNotice(null);
      setActionError(
        errorText(
          error,
          "Could not save the provider credential. Check that server-side encryption is configured.",
        ),
      );
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (target: ProviderName) => deleteProviderSecret(target),
    onSuccess: (_result, target) => {
      setDeleteTarget(null);
      setNotice(`${providerLabel(target)} credential deleted.`);
      setActionError(null);
      invalidate();
    },
    onError: (error) => {
      setDeleteTarget(null);
      setNotice(null);
      setActionError(errorText(error, "Could not delete the provider credential."));
    },
  });

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const label = labelInput.trim();
    const secret = secretInput.trim();
    const labelProblem = label.length === 0 ? "Enter a label for this credential." : null;
    const secretProblem = secret.length === 0 ? "Paste the provider API key." : null;
    setLabelError(labelProblem);
    setSecretError(secretProblem);
    if (labelProblem || secretProblem) return;
    saveMutation.mutate({ target: provider, label, secret });
  }

  const byProvider = new Map<ProviderName, ProviderSecret>();
  for (const item of secretsQuery.data?.items ?? []) {
    byProvider.set(item.provider, item);
  }
  const editing = byProvider.get(provider) ?? null;

  return (
    <div className={styles.panelStack}>
      <Feedback notice={notice} error={actionError} />

      <section className={styles.card} aria-labelledby="settings-secrets-heading">
        <div className={styles.cardHeader}>
          <div>
            <h2 id="settings-secrets-heading" className={styles.cardTitle}>
              Provider credentials
            </h2>
            <p className={styles.cardCopy}>
              Credentials are encrypted at rest with AES-256-GCM and are never returned by the API
              after saving. Only metadata is shown here.
            </p>
          </div>
        </div>

        {secretsQuery.isPending ? (
          <p className={styles.loadingLine} role="status">
            Loading provider credentials…
          </p>
        ) : secretsQuery.isError ? (
          <div className={styles.inlineError} role="alert">
            <span>{errorText(secretsQuery.error, "Could not load provider credentials.")}</span>
            <Button size="sm" onClick={() => void secretsQuery.refetch()}>
              Retry
            </Button>
          </div>
        ) : (
          <ul className={styles.providerList}>
            {PROVIDERS.map((item) => {
              const stored = byProvider.get(item.id);
              return (
                <li key={item.id} className={styles.providerRow}>
                  <div className={styles.providerInfo}>
                    <div className={styles.providerHeading}>
                      <span className={styles.providerName}>{item.label}</span>
                      {stored ? (
                        <Badge tone="success" dot>
                          Configured · v{stored.key_version}
                        </Badge>
                      ) : (
                        <Badge tone="neutral" dot>
                          Not configured
                        </Badge>
                      )}
                    </div>
                    {stored ? (
                      <span className={styles.providerMeta}>
                        {stored.label} · updated {formatTimestamp(stored.updated_at)}
                      </span>
                    ) : (
                      <span className={styles.providerMeta}>
                        No credential stored for this provider.
                      </span>
                    )}
                  </div>
                  {stored ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={deleteMutation.isPending}
                      onClick={() => setDeleteTarget(item.id)}
                    >
                      Delete
                    </Button>
                  ) : null}
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section className={styles.card} aria-labelledby="settings-secret-form-heading">
        <div className={styles.cardHeader}>
          <div>
            <h2 id="settings-secret-form-heading" className={styles.cardTitle}>
              {editing ? "Rotate credential" : "Add credential"}
            </h2>
            <p className={styles.cardCopy}>
              Saving over an existing provider replaces the stored secret and increments its key
              version. The previous secret is discarded.
            </p>
          </div>
        </div>
        <form className={styles.formStack} onSubmit={handleSubmit} noValidate>
          <div className={styles.formGrid}>
            <div className={styles.roleField}>
              <span className={styles.fieldLabel}>Provider</span>
              <DropdownMenu
                trigger={
                  <DropdownTrigger aria-label="Provider">{providerLabel(provider)}</DropdownTrigger>
                }
                items={PROVIDERS.map((item) => ({
                  id: item.id,
                  label: item.label,
                  onSelect: () => {
                    setProvider(item.id);
                    const existing = byProvider.get(item.id);
                    setLabelInput(existing?.label ?? "");
                    setSecretInput("");
                    setLabelError(null);
                    setSecretError(null);
                  },
                }))}
                selectionMode="radio"
                selectedId={provider}
              />
            </div>
            <Field label="Label" error={labelError ?? undefined}>
              {({ id, describedBy, invalid }) => (
                <Input
                  id={id}
                  aria-describedby={describedBy}
                  aria-invalid={invalid || undefined}
                  placeholder="Production evaluation key"
                  value={labelInput}
                  onChange={(event) => setLabelInput(event.target.value)}
                />
              )}
            </Field>
            <Field
              label="Secret"
              hint="Write-only. It is cleared from this form as soon as the save succeeds."
              error={secretError ?? undefined}
            >
              {({ id, describedBy, invalid }) => (
                <Input
                  id={id}
                  type="password"
                  autoComplete="new-password"
                  spellCheck={false}
                  aria-describedby={describedBy}
                  aria-invalid={invalid || undefined}
                  placeholder={editing ? "Paste the replacement key" : "Paste the provider API key"}
                  value={secretInput}
                  onChange={(event) => setSecretInput(event.target.value)}
                />
              )}
            </Field>
          </div>
          <div className={styles.formActions}>
            <Button type="submit" variant="primary" loading={saveMutation.isPending}>
              {editing ? "Rotate credential" : "Save credential"}
            </Button>
          </div>
        </form>
      </section>

      <Dialog
        open={deleteTarget !== null}
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null);
        }}
        title="Delete provider credential?"
        description={
          deleteTarget
            ? `The stored ${providerLabel(deleteTarget)} credential will be permanently removed. Judge or model calls that depend on it will fail until a new credential is saved.`
            : undefined
        }
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleteTarget(null)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              loading={deleteMutation.isPending}
              onClick={() => {
                if (deleteTarget) deleteMutation.mutate(deleteTarget);
              }}
            >
              Delete credential
            </Button>
          </>
        }
      />
    </div>
  );
}

function providerLabel(provider: ProviderName): string {
  return PROVIDERS.find((item) => item.id === provider)?.label ?? provider;
}

function auditActor(event: AuditEvent): string {
  if (event.actor_type === "user") {
    return event.actor_user_id ? `User ${shortId(event.actor_user_id)}` : "User";
  }
  if (event.actor_type === "api_key") {
    return event.actor_api_key_id ? `API key ${shortId(event.actor_api_key_id)}` : "API key";
  }
  return "System";
}

function auditTarget(event: AuditEvent): string {
  if (!event.target_type && !event.target_id) return "-";
  const id = event.target_id
    ? event.target_id.length > 16
      ? shortId(event.target_id)
      : event.target_id
    : null;
  if (event.target_type && id) return `${event.target_type} · ${id}`;
  return event.target_type ?? id ?? "-";
}

function AuditTab() {
  const [actionInput, setActionInput] = useState("");
  const [appliedAction, setAppliedAction] = useState("");

  const auditQuery = useInfiniteQuery({
    queryKey: ["project-audit", { action: appliedAction }],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam, signal }) =>
      listAuditEvents(
        {
          limit: 50,
          cursor: pageParam,
          action: appliedAction || undefined,
        },
        signal,
      ),
    getNextPageParam: (lastPage) => lastPage.next_cursor,
  });

  function handleFilterSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const next = actionInput.trim();
    if (next === appliedAction) {
      void auditQuery.refetch();
      return;
    }
    setAppliedAction(next);
  }

  const events = auditQuery.data?.pages.flatMap((page) => page.items) ?? [];
  const loadMoreFailed = auditQuery.isFetchNextPageError;
  const loadMoreError = auditQuery.error;
  const hasNextPage = auditQuery.hasNextPage;
  const fetchingNextPage = auditQuery.isFetchingNextPage;
  const fetchNextAuditPage = auditQuery.fetchNextPage;

  return (
    <div className={styles.panelStack}>
      <section className={styles.card} aria-labelledby="settings-audit-heading">
        <div className={styles.cardHeader}>
          <div>
            <h2 id="settings-audit-heading" className={styles.cardTitle}>
              Audit log
            </h2>
            <p className={styles.cardCopy}>
              Project-scoped record of authentication, access, spend, credential and configuration
              changes. Metadata never contains secrets or raw trace content.
            </p>
          </div>
        </div>

        <form className={styles.filterForm} onSubmit={handleFilterSubmit}>
          <Field label="Action filter">
            {({ id }) => (
              <Input
                id={id}
                placeholder="e.g. project.settings_updated"
                value={actionInput}
                onChange={(event) => setActionInput(event.target.value)}
              />
            )}
          </Field>
          <div className={styles.formActions}>
            <Button type="submit" variant="primary">
              Apply filter
            </Button>
            {appliedAction || actionInput ? (
              <Button
                variant="ghost"
                onClick={() => {
                  setActionInput("");
                  setAppliedAction("");
                }}
              >
                Clear
              </Button>
            ) : null}
          </div>
        </form>

        {auditQuery.isPending ? (
          <p className={styles.loadingLine} role="status">
            Loading audit events…
          </p>
        ) : auditQuery.isError ? (
          <div className={styles.inlineError} role="alert">
            <span>{errorText(auditQuery.error, "Could not load the audit log.")}</span>
            <Button size="sm" onClick={() => void auditQuery.refetch()}>
              Retry
            </Button>
          </div>
        ) : events.length === 0 ? (
          <div className={shared.statePanel}>
            <h3 className={shared.stateTitle}>
              {appliedAction ? "No matching audit events" : "No audit events yet"}
            </h3>
            <p className={shared.stateCopy}>
              {appliedAction
                ? `No recorded actions match “${appliedAction}”. Try a broader filter or clear it.`
                : "Owner and member activity in this project will appear here as it happens."}
            </p>
          </div>
        ) : (
          <>
            <Table label="Audit events">
              <THead>
                <Tr>
                  <Th>Time</Th>
                  <Th>Action</Th>
                  <Th>Actor</Th>
                  <Th>Target</Th>
                  <Th>Details</Th>
                </Tr>
              </THead>
              <TBody>
                {events.map((event) => {
                  const timestamp = formatTimestampParts(event.created_at);
                  const metadataKeys = Object.keys(event.metadata);
                  const metadataText =
                    metadataKeys.length === 0 ? "-" : JSON.stringify(event.metadata);
                  return (
                    <Tr key={event.id}>
                      <Td>
                        <div className={shared.cellStack}>
                          <span className={shared.timestampDate}>{timestamp.date}</span>
                          <span className={shared.cellSecondary}>{timestamp.time}</span>
                        </div>
                      </Td>
                      <Td mono>{event.action}</Td>
                      <Td>{auditActor(event)}</Td>
                      <Td>
                        <span className={styles.targetCell}>{auditTarget(event)}</span>
                      </Td>
                      <Td>
                        <code className={styles.metadataCell} title={metadataText}>
                          {metadataText}
                        </code>
                      </Td>
                    </Tr>
                  );
                })}
              </TBody>
            </Table>
            <div className={shared.tableMeta}>
              <span>
                {events.length} {events.length === 1 ? "event" : "events"} loaded
                {auditQuery.hasNextPage ? " · more available" : ""}
              </span>
            </div>
            {loadMoreFailed ? (
              <div className={shared.nextPageError} role="alert">
                <span>{errorText(loadMoreError, "Could not load more audit events.")}</span>
                <Button size="sm" onClick={() => void fetchNextAuditPage()}>
                  Retry
                </Button>
              </div>
            ) : null}
            {hasNextPage ? (
              <div className={shared.loadMoreRow}>
                <Button
                  variant="secondary"
                  loading={fetchingNextPage}
                  onClick={() => void fetchNextAuditPage()}
                >
                  Load more events
                </Button>
              </div>
            ) : null}
          </>
        )}
      </section>
    </div>
  );
}

export default function SettingsPage() {
  const { role, activeProject } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();

  const tabParam = searchParams.get("tab");
  const activeTab: SettingsTab = isSettingsTab(tabParam) ? tabParam : "general";

  const settingsQuery = useQuery({
    queryKey: ["project-settings"],
    queryFn: ({ signal }) => getProjectSettings(signal),
    enabled: role === "owner",
  });

  function handleTabChange(value: string) {
    const next: SettingsTab = isSettingsTab(value) ? value : "general";
    setSearchParams(next === "general" ? {} : { tab: next }, { replace: true });
  }

  function handleSettingsUpdated(updated: ProjectSettings) {
    queryClient.setQueryData<ProjectSettings>(["project-settings"], updated);
    void queryClient.invalidateQueries({ queryKey: ["project-audit"] });
  }

  return (
    <div className={shared.page}>
      <header className={shared.pageHeader}>
        <div className={shared.titleGroup}>
          <p className={shared.eyebrow}>Workspace</p>
          <h1 className={shared.title}>Settings</h1>
          <p className={shared.subtitle}>
            {activeProject
              ? `Owner controls for ${activeProject.name}: retention, spend, access, credentials and audit.`
              : "Owner controls for retention, spend, access, credentials and audit."}
          </p>
        </div>
      </header>

      {role !== "owner" ? (
        <SettingsStatePanel
          title="Owner access required"
          copy="Retention, spend controls, membership, provider credentials and the audit log are visible to project owners. Ask an owner if you need a change."
        />
      ) : settingsQuery.isPending ? (
        <div className={styles.loadingStack} role="status" aria-label="Loading project settings">
          <div className={shared.skeleton}>
            <div className={shared.skeletonRow}>
              <span className={shared.skeletonBar} style={{ width: "22%" }} />
              <span className={shared.skeletonBar} style={{ width: "16%" }} />
            </div>
            <div className={shared.skeletonRow}>
              <span className={shared.skeletonBar} style={{ width: "30%" }} />
              <span className={shared.skeletonBar} style={{ width: "12%" }} />
            </div>
          </div>
          <span className="bv-visually-hidden">Loading project settings…</span>
        </div>
      ) : settingsQuery.isError ? (
        <div className={shared.statePanel} role="alert">
          <h2 className={shared.stateTitle}>Could not load project settings</h2>
          <p className={shared.stateCopy}>
            {errorText(settingsQuery.error, "The settings request failed.")}
          </p>
          {settingsQuery.error instanceof ApiError && settingsQuery.error.requestId ? (
            <span className={shared.errorDetail}>request {settingsQuery.error.requestId}</span>
          ) : null}
          <div className={shared.stateActions}>
            <Button variant="primary" onClick={() => void settingsQuery.refetch()}>
              Retry
            </Button>
          </div>
        </div>
      ) : (
        <Tabs value={activeTab} onValueChange={handleTabChange} className={styles.tabsRoot}>
          <TabsList className={styles.tabsList} aria-label="Settings sections">
            <TabsTrigger value="general">General</TabsTrigger>
            <TabsTrigger value="spend">Spend</TabsTrigger>
            <TabsTrigger value="members">Members</TabsTrigger>
            <TabsTrigger value="secrets">Provider keys</TabsTrigger>
            <TabsTrigger value="audit">Audit log</TabsTrigger>
          </TabsList>
          <TabsContent value="general">
            <GeneralTab settings={settingsQuery.data} onSettingsUpdated={handleSettingsUpdated} />
          </TabsContent>
          <TabsContent value="spend">
            <SpendTab settings={settingsQuery.data} onSettingsUpdated={handleSettingsUpdated} />
          </TabsContent>
          <TabsContent value="members">
            <MembersTab />
          </TabsContent>
          <TabsContent value="secrets">
            <SecretsTab />
          </TabsContent>
          <TabsContent value="audit">
            <AuditTab />
          </TabsContent>
        </Tabs>
      )}
    </div>
  );
}
