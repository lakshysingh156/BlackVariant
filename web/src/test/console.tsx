import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import { createMemoryRouter, createRoutesFromElements, RouterProvider } from "react-router-dom";
import { vi } from "vitest";

import type {
  AuditEvent,
  ProjectMember,
  ProjectSettings,
  ProviderSecret,
  RetentionPurgeReport,
  Role,
  RunDetail,
  RunSummary,
  ScenarioDetail,
  ScenarioSummary,
  ScenarioTrendSummary,
  ScenarioValidationResponse,
  TrendPoint,
  VerdictRecord,
  VerdictTotals,
} from "../api/types";
import { AuthProvider, type AuthSession } from "../lib/auth";

export const TEST_CSRF_TOKEN = "csrf_test_token_1234";
export const TEST_USER_ID = "0190f3a0-0000-7000-8000-000000000900";
export const TEST_USER = {
  id: TEST_USER_ID,
  email: "owner@example.com",
  name: "Avery Owner",
  created_at: "2026-12-20T09:00:00Z",
};
export const TEST_PROJECT = {
  project_id: "0190f3a0-0000-7000-8000-000000000000",
  name: "Refund agent",
  slug: "refund-agent",
  role: "owner" as Role,
};
export const PROJECT_ID = TEST_PROJECT.project_id;
export const PROJECT_ID_TWO = "0190f3a0-0000-7000-8000-000000000050";
export const TEST_PROJECT_TWO = {
  project_id: PROJECT_ID_TWO,
  name: "Support triage",
  slug: "support-triage",
  role: "member" as Role,
};
export const TEST_SESSION: AuthSession = {
  user: TEST_USER,
  projects: [TEST_PROJECT],
  activeProjectId: PROJECT_ID,
  csrfToken: TEST_CSRF_TOKEN,
  guest: false,
};

export function makeAuthSession(overrides: Partial<AuthSession> = {}): AuthSession {
  return { ...TEST_SESSION, ...overrides };
}

export function sessionWithRole(role: Role): AuthSession {
  return makeAuthSession({ projects: [{ ...TEST_PROJECT, role }] });
}

export type ProjectSettingsOverrides = Omit<Partial<ProjectSettings>, "project"> & {
  project?: Partial<ProjectSettings["project"]>;
};

export function makeProjectSettings(overrides: ProjectSettingsOverrides = {}): ProjectSettings {
  const { project, ...rest } = overrides;
  return {
    project: {
      id: PROJECT_ID,
      name: TEST_PROJECT.name,
      slug: TEST_PROJECT.slug,
      kill_switch: false,
      monthly_budget_usd: null,
      max_cost_per_run_usd: null,
      retention_days: null,
      max_concurrent_runs: null,
      created_at: "2026-12-20T09:00:00Z",
      updated_at: CREATED_AT,
      ...project,
    },
    effective_retention_days: 30,
    effective_max_concurrent_runs: 4,
    month_to_date_spend_usd: 12.5,
    ...rest,
  };
}

export function makeMember(overrides: Partial<ProjectMember> = {}): ProjectMember {
  return {
    user_id: TEST_USER_ID,
    email: TEST_USER.email,
    name: TEST_USER.name,
    role: "owner",
    created_at: "2026-12-20T09:00:00Z",
    ...overrides,
  };
}

export function makeProviderSecret(overrides: Partial<ProviderSecret> = {}): ProviderSecret {
  return {
    provider: "anthropic",
    label: "Production evaluation key",
    key_version: 1,
    created_at: "2026-12-20T09:00:00Z",
    updated_at: CREATED_AT,
    ...overrides,
  };
}

export function makeAuditEvent(overrides: Partial<AuditEvent> = {}): AuditEvent {
  return {
    id: "0190f3a0-0000-7000-8000-000000000700",
    project_id: PROJECT_ID,
    actor_type: "user",
    actor_user_id: TEST_USER_ID,
    actor_api_key_id: null,
    action: "project.settings_updated",
    target_type: "project",
    target_id: PROJECT_ID,
    metadata: { changed_fields: ["retention_days"] },
    request_id: "req_audit_1",
    created_at: CREATED_AT,
    ...overrides,
  };
}

export function makePurgeReport(
  overrides: Partial<RetentionPurgeReport> = {},
): RetentionPurgeReport {
  return {
    projects_scanned: 1,
    traces_deleted: 4,
    runs_deleted: 2,
    idempotency_keys_deleted: 1,
    audit_events_deleted: 3,
    sessions_deleted: 5,
    ...overrides,
  };
}
export const RUN_ID = "0190f3a0-0000-7000-8000-000000000001";
export const RUN_ID_TWO = "0190f3a0-0000-7000-8000-000000000002";
export const SCENARIO_ID = "0190f3a0-0000-7000-8000-000000000200";
export const SCENARIO_ID_TWO = "0190f3a0-0000-7000-8000-000000000201";
export const CREATED_AT = "2026-12-22T10:00:00Z";

export function makeRunSummary(overrides: Partial<RunSummary> = {}): RunSummary {
  return {
    id: RUN_ID,
    project_id: PROJECT_ID,
    name: "refund-agent-suite",
    verdict: "pass",
    blocks_release: false,
    scenario_count: 3,
    repeats: 5,
    pass_count: 3,
    regression_count: 0,
    flaky_count: 0,
    improved_count: 0,
    candidate: { name: "prompt-v2", description: null, metadata: {} },
    metadata: {},
    created_at: CREATED_AT,
    updated_at: CREATED_AT,
    ...overrides,
  };
}

export function makeVerdict(overrides: Partial<VerdictRecord> = {}): VerdictRecord {
  return {
    id: "0190f3a0-0000-7000-8000-000000000100",
    run_id: RUN_ID,
    scenario_id: "0190f3a0-0000-7000-8000-000000000200",
    scenario_name: "billing refund",
    scenario_version: 1,
    verdict: "pass",
    repeats: 5,
    baseline_passed: 5,
    candidate_passed: 5,
    baseline_pass_rate: 1,
    candidate_pass_rate: 1,
    flakiness_score: 0,
    noise_margin: 0,
    reason: "Pass rate unchanged at 5/5; baseline is stable.",
    created_at: CREATED_AT,
    updated_at: CREATED_AT,
    ...overrides,
  };
}

export function makeRunDetail(overrides: Partial<RunDetail> = {}): RunDetail {
  const { verdicts, ...summaryOverrides } = overrides;
  return {
    ...makeRunSummary({
      verdict: "regression",
      blocks_release: true,
      scenario_count: 4,
      pass_count: 1,
      regression_count: 1,
      flaky_count: 1,
      improved_count: 1,
      ...summaryOverrides,
    }),
    verdicts: verdicts ?? [],
  };
}

export const SCENARIO_YAML = `scenario_version: 1
name: billing refund
description: Refunds delivered orders.
tags: [refund, billing]
user_turns:
  - Please refund order ORD-1001
tools:
  get_order: read
  refund_order: write
simulation:
  strategy: exact
  unmatched: fail
checks:
  - type: tool_called
    name: refund_order
`;

export function makeScenarioSummary(overrides: Partial<ScenarioSummary> = {}): ScenarioSummary {
  return {
    id: SCENARIO_ID,
    project_id: PROJECT_ID,
    name: "billing refund",
    description: "Refunds delivered orders.",
    tags: ["refund", "billing"],
    latest_version: 2,
    created_at: CREATED_AT,
    updated_at: CREATED_AT,
    ...overrides,
  };
}

export function makeScenarioDetail(overrides: Partial<ScenarioDetail> = {}): ScenarioDetail {
  const { version, ...summaryOverrides } = overrides;
  const summary = makeScenarioSummary(summaryOverrides);
  return {
    ...summary,
    version: version ?? {
      version: summary.latest_version,
      schema_version: 1,
      source_trace_id: null,
      created_at: summary.updated_at,
      scenario_id: summary.id,
      yaml: SCENARIO_YAML,
      scenario: { scenario_version: 1, name: summary.name },
    },
  };
}

export function makeValidation(
  overrides: Partial<ScenarioValidationResponse> = {},
): ScenarioValidationResponse {
  return {
    valid: true,
    kind: "ok",
    message: null,
    errors: [],
    summary: {
      name: "billing refund",
      description: "Refunds delivered orders.",
      tags: ["refund", "billing"],
      user_turns: 1,
      checks: 1,
      recorded_calls: 0,
      read_tools: ["get_order"],
      write_tools: ["refund_order"],
    },
    ...overrides,
  };
}

export function makeTrendPoint(overrides: Partial<TrendPoint> = {}): TrendPoint {
  return {
    verdict_id: "0190f3a0-0000-7000-8000-000000000300",
    run_id: RUN_ID,
    run_name: "refund-agent-suite",
    candidate_name: "prompt-v2",
    scenario_id: SCENARIO_ID,
    scenario_name: "billing refund",
    scenario_version: 2,
    verdict: "pass",
    blocks_release: false,
    quarantined: false,
    repeats: 5,
    baseline_passed: 5,
    candidate_passed: 5,
    baseline_pass_rate: 1,
    candidate_pass_rate: 1,
    flakiness_score: 0,
    noise_margin: 0,
    reason: "Pass rate unchanged at 5/5; baseline is stable.",
    created_at: CREATED_AT,
    ...overrides,
  };
}

export function makeTrendTotals(overrides: Partial<VerdictTotals> = {}): VerdictTotals {
  return {
    pass_count: 0,
    regression_count: 0,
    flaky_count: 0,
    improved_count: 0,
    ...overrides,
  };
}

export function makeTrendSummary(
  overrides: Partial<ScenarioTrendSummary> = {},
): ScenarioTrendSummary {
  const latest = overrides.latest ?? makeTrendPoint();
  return {
    scenario: makeScenarioSummary(),
    latest_at: CREATED_AT,
    total: 1,
    totals: makeTrendTotals({ pass_count: 1 }),
    latest,
    recent: [latest],
    ...overrides,
  };
}

export interface StubResponseInit {
  status?: number;
  statusText?: string;
  requestId?: string | null;
  jsonError?: boolean;
  textBody?: string;
}

export function jsonResponse(body: unknown, init: StubResponseInit = {}): Response {
  const status = init.status ?? 200;
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: init.statusText ?? (status === 204 ? "No Content" : status < 400 ? "OK" : "Error"),
    headers: {
      get: (name: string) =>
        name.toLowerCase() === "x-request-id" && init.requestId ? init.requestId : null,
    },
    json: async () => {
      if (init.jsonError) {
        throw new SyntaxError("Unexpected token");
      }
      return body;
    },
    text: async () => {
      if (init.jsonError) {
        throw new SyntaxError("Unexpected token");
      }
      return init.textBody ?? "";
    },
  } as unknown as Response;
}

export interface ProblemOptions {
  type?: string;
  detail?: string;
  errors?: { location: string; message: string; type: string }[];
  requestId?: string | null;
}

export function problemResponse(
  status: number,
  title: string,
  options: ProblemOptions = {},
): Response {
  const body: Record<string, unknown> = {
    type: options.type ?? "about:blank",
    title,
    status,
    detail: options.detail ?? title,
  };
  if (options.errors) body.errors = options.errors;
  if (options.requestId) body.request_id = options.requestId;
  return jsonResponse(body, {
    status,
    statusText: title,
    requestId: options.requestId ?? null,
  });
}

export function mockFetch(
  handler: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>,
) {
  const mock = vi.fn(handler);
  vi.stubGlobal("fetch", mock);
  return mock;
}

export function fetchUrl(input: RequestInfo | URL): string {
  if (typeof input === "string") return input;
  if (input instanceof URL) return input.toString();
  return input.url;
}

export function fetchHeader(init: RequestInit | undefined, name: string): string | null {
  const headers = init?.headers;
  if (!headers) return null;
  if (headers instanceof Headers) return headers.get(name);
  if (Array.isArray(headers)) {
    const lower = name.toLowerCase();
    const found = headers.find(([key]) => key.toLowerCase() === lower);
    return found ? found[1] : null;
  }
  const lower = name.toLowerCase();
  const record = headers as Record<string, string>;
  const match = Object.keys(record).find((key) => key.toLowerCase() === lower);
  return match ? (record[match] ?? null) : null;
}

export function createTestQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
        staleTime: 0,
        gcTime: Infinity,
      },
    },
  });
}

export interface RenderConsoleOptions {
  /** Injected session; defaults to TEST_SESSION. Pass null for an anonymous user. */
  session?: AuthSession | null;
  /** Exercise the real /v1/auth/me bootstrap instead of injecting a session. */
  bootstrapAuth?: boolean;
}

export function renderConsole(
  initialEntry: string,
  routes: ReactNode,
  options: RenderConsoleOptions = {},
) {
  const queryClient = createTestQueryClient();
  const router = createMemoryRouter(createRoutesFromElements(routes), {
    initialEntries: [initialEntry],
  });
  const session = options.session === undefined ? TEST_SESSION : options.session;
  const result = render(
    <QueryClientProvider client={queryClient}>
      {options.bootstrapAuth ? (
        <AuthProvider>
          <RouterProvider router={router} />
        </AuthProvider>
      ) : (
        <AuthProvider initialSession={session}>
          <RouterProvider router={router} />
        </AuthProvider>
      )}
    </QueryClientProvider>,
  );
  return { ...result, queryClient, router };
}
