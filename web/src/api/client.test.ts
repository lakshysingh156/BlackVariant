import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { signInWithPassword } from "../api/auth";
import { ApiError, configureApiSession, requestJson, resetApiSession } from "./client";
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
} from "./project";
import { getRun, getRunScenarioComparison, listRuns, exportRunCsv } from "./runs";
import { addScenarioVersion, createScenario, listScenarios, validateScenario } from "./scenarios";
import { getScenarioTrends, listTrends } from "./trends";
import {
  TEST_CSRF_TOKEN,
  TEST_PROJECT,
  fetchHeader,
  fetchUrl,
  jsonResponse,
  makeProjectSettings,
  makeProviderSecret,
  makeRunDetail,
  makeRunSummary,
  makeScenarioDetail,
  makeValidation,
  mockFetch,
  problemResponse,
  PROJECT_ID,
} from "../test/console";

describe("API client", () => {
  beforeEach(() => {
    configureApiSession({
      csrfToken: TEST_CSRF_TOKEN,
      projectId: PROJECT_ID,
      onUnauthorized: null,
    });
  });

  afterEach(() => {
    resetApiSession();
    vi.unstubAllGlobals();
  });

  it("sends session list requests with project scope and filters", async () => {
    const payload = { items: [makeRunSummary()], next_cursor: "cursor_2" };
    const fetchMock = mockFetch(async () => jsonResponse(payload));

    const result = await listRuns({
      limit: 10,
      cursor: "abc",
      verdict: "regression",
      order: "oldest",
    });

    expect(result).toEqual(payload);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [input, init] = fetchMock.mock.calls[0] ?? [];
    expect(input).toBeDefined();
    expect(fetchUrl(input as RequestInfo | URL)).toBe(
      "/v1/runs?limit=10&cursor=abc&verdict=regression&order=oldest",
    );
    expect(init?.method).toBe("GET");
    expect(init?.credentials).toBe("include");
    expect(fetchHeader(init, "X-BV-Project-ID")).toBe(PROJECT_ID);
    expect(fetchHeader(init, "Authorization")).toBeNull();
    expect(fetchHeader(init, "X-CSRF-Token")).toBeNull();
    expect(fetchHeader(init, "Accept")).toBe("application/json");
  });

  it("omits optional query params", async () => {
    const fetchMock = mockFetch(async () => jsonResponse({ items: [], next_cursor: null }));
    await listRuns();
    const [input] = fetchMock.mock.calls[0] ?? [];
    expect(fetchUrl(input as RequestInfo | URL)).toBe("/v1/runs");
  });

  it("encodes run ids in detail requests", async () => {
    const detail = makeRunDetail();
    const fetchMock = mockFetch(async () => jsonResponse(detail));
    const result = await getRun("run/with space");
    expect(result.id).toBe(detail.id);
    const [input] = fetchMock.mock.calls[0] ?? [];
    expect(fetchUrl(input as RequestInfo | URL)).toBe("/v1/runs/run%2Fwith%20space");
  });

  it("downloads CSV exports with the session cookie", async () => {
    const csv = "run_name,scenario_name\nPR 42,billing refund\n";
    const fetchMock = mockFetch(async () => jsonResponse(null, { textBody: csv }));
    const result = await exportRunCsv("run/with space");
    expect(result).toBe(csv);
    const [input, init] = fetchMock.mock.calls[0] ?? [];
    expect(fetchUrl(input as RequestInfo | URL)).toBe("/v1/runs/run%2Fwith%20space/export.csv");
    expect(init?.credentials).toBe("include");
    expect(fetchHeader(init, "X-BV-Project-ID")).toBe(PROJECT_ID);
    expect(fetchHeader(init, "Authorization")).toBeNull();
  });

  it("sends CSRF and project headers on unsafe project mutations", async () => {
    const settings = makeProjectSettings();
    const fetchMock = mockFetch(async (input) => {
      const url = fetchUrl(input as RequestInfo | URL);
      if (url === "/v1/project/retention/purge") {
        return jsonResponse({
          projects_scanned: 1,
          traces_deleted: 0,
          runs_deleted: 0,
          idempotency_keys_deleted: 0,
          audit_events_deleted: 0,
          sessions_deleted: 0,
        });
      }
      if (url.includes("/members/")) return jsonResponse(null, { status: 204 });
      if (url.includes("/provider-secrets/")) return jsonResponse(null, { status: 204 });
      return jsonResponse(settings);
    });

    await updateProjectSettings({ kill_switch: true, monthly_budget_usd: 250 });
    await purgeProjectRetention();
    await addMember("viewer@example.com", "viewer");
    await updateMemberRole("user-1", "member");
    await removeMember("user-1");
    await putProviderSecret("openai", "Prod key", "sk-secret");
    await deleteProviderSecret("openai");

    const calls = fetchMock.mock.calls;
    expect(fetchUrl(calls[0]?.[0] as RequestInfo | URL)).toBe("/v1/project/settings");
    expect(calls[0]?.[1]?.method).toBe("PATCH");
    expect(JSON.parse(String(calls[0]?.[1]?.body))).toEqual({
      kill_switch: true,
      monthly_budget_usd: 250,
    });
    expect(fetchHeader(calls[0]?.[1], "X-CSRF-Token")).toBe(TEST_CSRF_TOKEN);
    expect(fetchHeader(calls[0]?.[1], "X-BV-Project-ID")).toBe(PROJECT_ID);
    expect(fetchHeader(calls[0]?.[1], "Content-Type")).toBe("application/json");

    expect(calls[1]?.[1]?.method).toBe("POST");
    expect(calls[1]?.[1]?.body).toBeUndefined();
    expect(fetchHeader(calls[1]?.[1], "X-CSRF-Token")).toBe(TEST_CSRF_TOKEN);

    expect(calls[2]?.[1]?.method).toBe("POST");
    expect(JSON.parse(String(calls[2]?.[1]?.body))).toEqual({
      email: "viewer@example.com",
      role: "viewer",
    });
    expect(calls[3]?.[1]?.method).toBe("PATCH");
    expect(fetchUrl(calls[3]?.[0] as RequestInfo | URL)).toBe("/v1/project/members/user-1");
    expect(JSON.parse(String(calls[3]?.[1]?.body))).toEqual({ role: "member" });
    expect(calls[4]?.[1]?.method).toBe("DELETE");
    expect(fetchHeader(calls[4]?.[1], "X-CSRF-Token")).toBe(TEST_CSRF_TOKEN);

    expect(fetchUrl(calls[5]?.[0] as RequestInfo | URL)).toBe(
      "/v1/project/provider-secrets/openai",
    );
    expect(calls[5]?.[1]?.method).toBe("PUT");
    expect(JSON.parse(String(calls[5]?.[1]?.body))).toEqual({
      label: "Prod key",
      secret: "sk-secret",
    });
    expect(calls[6]?.[1]?.method).toBe("DELETE");
  });

  it("fetches owner project resources without unsafe headers", async () => {
    const settings = makeProjectSettings();
    const secret = makeProviderSecret();
    const fetchMock = mockFetch(async (input) => {
      const url = fetchUrl(input as RequestInfo | URL);
      if (url === "/v1/project/settings") return jsonResponse(settings);
      if (url === "/v1/project/members") return jsonResponse({ items: [] });
      if (url === "/v1/project/provider-secrets") return jsonResponse({ items: [secret] });
      return jsonResponse({ items: [], next_cursor: null });
    });

    await getProjectSettings();
    await listMembers();
    await listProviderSecrets();
    await listAuditEvents({ limit: 25, cursor: "c1", action: "project.settings_updated" });

    const calls = fetchMock.mock.calls;
    expect(fetchUrl(calls[3]?.[0] as RequestInfo | URL)).toBe(
      "/v1/project/audit?limit=25&cursor=c1&action=project.settings_updated",
    );
    expect(fetchHeader(calls[3]?.[1], "X-CSRF-Token")).toBeNull();
    expect(fetchHeader(calls[0]?.[1], "X-BV-Project-ID")).toBe(PROJECT_ID);
  });

  it("sends login as an unauthenticated JSON request", async () => {
    const me = {
      user: { id: "u1", email: "a@example.com", name: "A", created_at: "2026-12-20T00:00:00Z" },
      projects: [TEST_PROJECT],
      active_project_id: PROJECT_ID,
      role: "owner",
      csrf_token: TEST_CSRF_TOKEN,
    };
    const fetchMock = mockFetch(async () => jsonResponse(me));

    await signInWithPassword("a@example.com", "correct horse battery staple");

    const [input, init] = fetchMock.mock.calls[0] ?? [];
    expect(fetchUrl(input as RequestInfo | URL)).toBe("/v1/auth/login");
    expect(init?.method).toBe("POST");
    expect(init?.credentials).toBe("include");
    expect(fetchHeader(init, "X-BV-Project-ID")).toBeNull();
    expect(fetchHeader(init, "X-CSRF-Token")).toBeNull();
    expect(JSON.parse(String(init?.body))).toEqual({
      email: "a@example.com",
      password: "correct horse battery staple",
    });
  });

  it("notifies the session layer once when an authenticated request returns 401", async () => {
    const onUnauthorized = vi.fn();
    configureApiSession({ onUnauthorized });
    mockFetch(async () => problemResponse(401, "Unauthorized", { detail: "Session expired." }));

    const error = await listRuns().catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it("does not notify on 401 from an unauthenticated request", async () => {
    const onUnauthorized = vi.fn();
    configureApiSession({ onUnauthorized });
    mockFetch(async () => problemResponse(401, "Unauthorized", { detail: "Invalid credentials." }));

    const error = await requestJson("/v1/auth/login", {
      method: "POST",
      body: { email: "a@example.com", password: "wrong" },
      authenticated: false,
      projectId: null,
    }).catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it("turns RFC 7807 problem details into ApiError", async () => {
    mockFetch(async () =>
      problemResponse(422, "Request validation failed", {
        type: "https://blackvariant.dev/problems/validation",
        detail: "Request body failed validation.",
        errors: [{ location: "scenarios.0", message: "Field required", type: "missing" }],
        requestId: "req_123",
      }),
    );

    const error = await listRuns().catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    const apiError = error as ApiError;
    expect(apiError.status).toBe(422);
    expect(apiError.title).toBe("Request validation failed");
    expect(apiError.detail).toBe("Request body failed validation.");
    expect(apiError.type).toBe("https://blackvariant.dev/problems/validation");
    expect(apiError.requestId).toBe("req_123");
    expect(apiError.errors).toEqual([
      { location: "scenarios.0", message: "Field required", type: "missing" },
    ]);
    expect(apiError.message).toBe("Request body failed validation.");
  });

  it("falls back to status text when an error body is not JSON", async () => {
    mockFetch(async () =>
      jsonResponse(null, { status: 502, statusText: "Bad Gateway", jsonError: true }),
    );
    const error = (await listRuns().catch((caught: unknown) => caught)) as ApiError;
    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(502);
    expect(error.title).toBe("Bad Gateway");
    expect(error.detail).toBe("Bad Gateway");
    expect(error.errors).toEqual([]);
  });

  it("reports network failures as status 0", async () => {
    mockFetch(async () => {
      throw new TypeError("Failed to fetch");
    });
    const error = (await listRuns().catch((caught: unknown) => caught)) as ApiError;
    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(0);
    expect(error.title).toBe("Network error");
    expect(error.detail).toContain("Could not reach the Blackvariant API");
  });

  it("reports unreadable success bodies", async () => {
    mockFetch(async () => jsonResponse(null, { status: 200, jsonError: true, requestId: "req_9" }));
    const error = (await listRuns().catch((caught: unknown) => caught)) as ApiError;
    expect(error).toBeInstanceOf(ApiError);
    expect(error.title).toBe("Invalid response");
    expect(error.requestId).toBe("req_9");
  });

  it("times out a stalled request with a status 0 ApiError", async () => {
    vi.useFakeTimers();
    try {
      const fetchMock = vi.fn(
        (_input: RequestInfo | URL, init?: RequestInit) =>
          new Promise<Response>((_resolve, reject) => {
            init?.signal?.addEventListener("abort", () => {
              reject(new DOMException("The operation was aborted.", "AbortError"));
            });
          }),
      );
      vi.stubGlobal("fetch", fetchMock);

      const pending = requestJson<unknown>("/v1/runs", { timeoutMs: 100 });
      const rejection = expect(pending).rejects.toMatchObject({
        status: 0,
        title: "Request timed out",
        detail:
          "The Blackvariant API did not respond in time. Check that the server is running and retry.",
      });

      await vi.advanceTimersByTimeAsync(100);
      await rejection;
      expect(fetchMock.mock.calls[0]?.[1]?.signal?.aborted).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });

  it("propagates caller aborts instead of turning them into network errors", async () => {
    const controller = new AbortController();
    const fetchMock = vi.fn(
      (_input: RequestInfo | URL, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () => {
            reject(new DOMException("The operation was aborted.", "AbortError"));
          });
        }),
    );
    vi.stubGlobal("fetch", fetchMock);
    try {
      const pending = requestJson<unknown>("/v1/runs", { signal: controller.signal });
      const rejection = expect(pending).rejects.toMatchObject({ name: "AbortError" });

      controller.abort();
      await rejection;
      expect(fetchMock).toHaveBeenCalledTimes(1);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("sends scenario list filters, validation posts, and version appends as JSON", async () => {
    const scenario = makeScenarioDetail();
    const fetchMock = mockFetch(async (input) => {
      const url = fetchUrl(input as RequestInfo | URL);
      if (url === "/v1/scenarios/validate") return jsonResponse(makeValidation());
      if (url.startsWith("/v1/scenarios?")) {
        return jsonResponse({ items: [scenario], next_cursor: null });
      }
      if (url === `/v1/scenarios/${scenario.id}/versions`) {
        return jsonResponse(scenario.version, { status: 201 });
      }
      return jsonResponse(scenario, { status: 201 });
    });

    await listScenarios({ limit: 10, cursor: "abc", tag: "refund", order: "oldest" });
    await validateScenario("name: refund");
    await createScenario("name: refund");
    await addScenarioVersion(scenario.id, "name: refund v3");

    const calls = fetchMock.mock.calls;
    expect(fetchUrl(calls[0]?.[0] as RequestInfo | URL)).toBe(
      "/v1/scenarios?limit=10&cursor=abc&tag=refund&order=oldest",
    );
    expect(calls[0]?.[1]?.method).toBe("GET");
    expect(fetchUrl(calls[1]?.[0] as RequestInfo | URL)).toBe("/v1/scenarios/validate");
    expect(calls[1]?.[1]?.method).toBe("POST");
    expect(JSON.parse(String(calls[1]?.[1]?.body))).toEqual({ yaml: "name: refund" });
    expect(fetchHeader(calls[1]?.[1], "Content-Type")).toBe("application/json");
    expect(fetchHeader(calls[1]?.[1], "X-CSRF-Token")).toBe(TEST_CSRF_TOKEN);
    expect(fetchHeader(calls[1]?.[1], "X-BV-Project-ID")).toBe(PROJECT_ID);
    expect(fetchUrl(calls[2]?.[0] as RequestInfo | URL)).toBe("/v1/scenarios");
    expect(calls[2]?.[1]?.method).toBe("POST");
    expect(fetchUrl(calls[3]?.[0] as RequestInfo | URL)).toBe(
      `/v1/scenarios/${scenario.id}/versions`,
    );
    expect(JSON.parse(String(calls[3]?.[1]?.body))).toEqual({ yaml: "name: refund v3" });
  });

  it("requests comparison evidence and trend projections with pagination", async () => {
    const detail = makeRunDetail();
    const fetchMock = mockFetch(async (input) => {
      const url = fetchUrl(input as RequestInfo | URL);
      if (url.includes("/scenarios/")) return jsonResponse({});
      return jsonResponse({ items: [], next_cursor: null });
    });

    await getRunScenarioComparison("run id", "scenario/id");
    await listTrends({ limit: 25, cursor: "cursor_2" });
    await getScenarioTrends("scenario/id", { limit: 10, cursor: "abc" });

    const calls = fetchMock.mock.calls;
    expect(fetchUrl(calls[0]?.[0] as RequestInfo | URL)).toBe(
      "/v1/runs/run%20id/scenarios/scenario%2Fid",
    );
    expect(fetchUrl(calls[1]?.[0] as RequestInfo | URL)).toBe(
      "/v1/trends?limit=25&cursor=cursor_2",
    );
    expect(fetchUrl(calls[2]?.[0] as RequestInfo | URL)).toBe(
      "/v1/scenarios/scenario%2Fid/trends?limit=10&cursor=abc",
    );
    expect(detail.id).toBeDefined();
  });
});
