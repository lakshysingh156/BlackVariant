import { describe, expect, it, vi } from "vitest";

import { ApiError, requestJson } from "./client";
import { getRun, getRunScenarioComparison, listRuns, exportRunCsv } from "./runs";
import { addScenarioVersion, createScenario, listScenarios, validateScenario } from "./scenarios";
import { getScenarioTrends, listTrends } from "./trends";
import {
  fetchAuthHeader,
  fetchUrl,
  jsonResponse,
  makeRunDetail,
  makeRunSummary,
  makeScenarioDetail,
  makeValidation,
  mockFetch,
  problemResponse,
  TEST_API_KEY,
} from "../test/console";

describe("API client", () => {
  it("sends authenticated list requests with filters and pagination", async () => {
    const payload = { items: [makeRunSummary()], next_cursor: "cursor_2" };
    const fetchMock = mockFetch(async () => jsonResponse(payload));

    const result = await listRuns(TEST_API_KEY, {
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
    expect(fetchAuthHeader(init)).toBe(`Bearer ${TEST_API_KEY}`);
    expect((init?.headers as Record<string, string>)["Accept"]).toBe("application/json");
  });

  it("omits optional query params", async () => {
    const fetchMock = mockFetch(async () => jsonResponse({ items: [], next_cursor: null }));
    await listRuns(TEST_API_KEY);
    const [input] = fetchMock.mock.calls[0] ?? [];
    expect(fetchUrl(input as RequestInfo | URL)).toBe("/v1/runs");
  });

  it("encodes run ids in detail requests", async () => {
    const detail = makeRunDetail();
    const fetchMock = mockFetch(async () => jsonResponse(detail));
    const result = await getRun(TEST_API_KEY, "run/with space");
    expect(result.id).toBe(detail.id);
    const [input] = fetchMock.mock.calls[0] ?? [];
    expect(fetchUrl(input as RequestInfo | URL)).toBe("/v1/runs/run%2Fwith%20space");
  });

  it("downloads CSV exports as authenticated text", async () => {
    const csv = "run_name,scenario_name\nPR 42,billing refund\n";
    const fetchMock = mockFetch(async () => jsonResponse(null, { textBody: csv }));
    const result = await exportRunCsv(TEST_API_KEY, "run/with space");
    expect(result).toBe(csv);
    const [input, init] = fetchMock.mock.calls[0] ?? [];
    expect(fetchUrl(input as RequestInfo | URL)).toBe("/v1/runs/run%2Fwith%20space/export.csv");
    expect(fetchAuthHeader(init)).toBe(`Bearer ${TEST_API_KEY}`);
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

    const error = await listRuns(TEST_API_KEY).catch((caught: unknown) => caught);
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
    const error = (await listRuns(TEST_API_KEY).catch((caught: unknown) => caught)) as ApiError;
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
    const error = (await listRuns(TEST_API_KEY).catch((caught: unknown) => caught)) as ApiError;
    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(0);
    expect(error.title).toBe("Network error");
    expect(error.detail).toContain("Could not reach the Blackvariant API");
  });

  it("reports unreadable success bodies", async () => {
    mockFetch(async () => jsonResponse(null, { status: 200, jsonError: true, requestId: "req_9" }));
    const error = (await listRuns(TEST_API_KEY).catch((caught: unknown) => caught)) as ApiError;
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

      const pending = requestJson<unknown>("/v1/runs", {
        apiKey: TEST_API_KEY,
        timeoutMs: 100,
      });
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
      vi.unstubAllGlobals();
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
      const pending = requestJson<unknown>("/v1/runs", {
        apiKey: TEST_API_KEY,
        signal: controller.signal,
      });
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

    await listScenarios(TEST_API_KEY, {
      limit: 10,
      cursor: "abc",
      tag: "refund",
      order: "oldest",
    });
    await validateScenario(TEST_API_KEY, "name: refund");
    await createScenario(TEST_API_KEY, "name: refund");
    await addScenarioVersion(TEST_API_KEY, scenario.id, "name: refund v3");

    const calls = fetchMock.mock.calls;
    expect(fetchUrl(calls[0]?.[0] as RequestInfo | URL)).toBe(
      "/v1/scenarios?limit=10&cursor=abc&tag=refund&order=oldest",
    );
    expect(calls[0]?.[1]?.method).toBe("GET");
    expect(fetchUrl(calls[1]?.[0] as RequestInfo | URL)).toBe("/v1/scenarios/validate");
    expect(calls[1]?.[1]?.method).toBe("POST");
    expect(JSON.parse(String(calls[1]?.[1]?.body))).toEqual({ yaml: "name: refund" });
    expect((calls[1]?.[1]?.headers as Record<string, string>)["Content-Type"]).toBe(
      "application/json",
    );
    expect(fetchAuthHeader(calls[1]?.[1])).toBe(`Bearer ${TEST_API_KEY}`);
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

    await getRunScenarioComparison(TEST_API_KEY, "run id", "scenario/id");
    await listTrends(TEST_API_KEY, { limit: 25, cursor: "cursor_2" });
    await getScenarioTrends(TEST_API_KEY, "scenario/id", { limit: 10, cursor: "abc" });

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
