import { describe, expect, it } from "vitest";

import { ApiError } from "./client";
import { getRun, listRuns } from "./runs";
import {
  fetchAuthHeader,
  fetchUrl,
  jsonResponse,
  makeRunDetail,
  makeRunSummary,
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
});
