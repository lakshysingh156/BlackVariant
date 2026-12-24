import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import { createMemoryRouter, createRoutesFromElements, RouterProvider } from "react-router-dom";
import { vi } from "vitest";

import type {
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
import { API_KEY_STORAGE_KEY, AuthProvider } from "../lib/auth";

export const TEST_API_KEY = "bv_test_key_1234";
export const PROJECT_ID = "0190f3a0-0000-7000-8000-000000000000";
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
    statusText: init.statusText ?? (status < 400 ? "OK" : "Error"),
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

export function fetchAuthHeader(init?: RequestInit): string | null {
  const headers = init?.headers;
  if (!headers) return null;
  if (headers instanceof Headers) return headers.get("Authorization");
  if (Array.isArray(headers)) return null;
  return (
    (headers as Record<string, string>)["Authorization"] ??
    (headers as Record<string, string>)["authorization"] ??
    null
  );
}

export function setStoredApiKey(key: string = TEST_API_KEY): void {
  window.sessionStorage.setItem(API_KEY_STORAGE_KEY, key);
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

export function renderConsole(initialEntry: string, routes: ReactNode) {
  const queryClient = createTestQueryClient();
  const router = createMemoryRouter(createRoutesFromElements(routes), {
    initialEntries: [initialEntry],
  });
  const result = render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <RouterProvider router={router} />
      </AuthProvider>
    </QueryClientProvider>,
  );
  return { ...result, queryClient, router };
}
