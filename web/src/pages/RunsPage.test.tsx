import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { AppShell } from "../components/AppShell";
import { API_KEY_STORAGE_KEY } from "../lib/auth";
import {
  fetchAuthHeader,
  fetchUrl,
  jsonResponse,
  makeRunSummary,
  mockFetch,
  problemResponse,
  renderConsole,
  RUN_ID,
  RUN_ID_TWO,
  setStoredApiKey,
  TEST_API_KEY,
} from "../test/console";
import RunsPage from "./RunsPage";

function consoleRoutes() {
  return (
    <Route element={<AppShell />}>
      <Route path="/runs" element={<RunsPage />} />
      <Route path="/runs/:runId" element={<h1>Run detail placeholder</h1>} />
    </Route>
  );
}

function lastParams(fetchMock: ReturnType<typeof mockFetch>): URLSearchParams {
  const call = fetchMock.mock.calls.at(-1);
  const url = new URL(fetchUrl(call?.[0] ?? ""), "http://localhost");
  return url.searchParams;
}

const regressionRun = makeRunSummary({
  id: RUN_ID,
  name: "refund-agent regression",
  verdict: "regression",
  blocks_release: true,
  scenario_count: 2,
  pass_count: 1,
  regression_count: 1,
  candidate: { name: "prompt-v2", description: null, metadata: {} },
});

const passRun = makeRunSummary({
  id: RUN_ID_TWO,
  name: "refund-agent pass",
  verdict: "pass",
  blocks_release: false,
  scenario_count: 3,
  pass_count: 3,
  candidate: { name: "tool-description-v2", description: null, metadata: {} },
});

describe("RunsPage", () => {
  it("shows a loading state, then dense run rows that open a run", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    let resolveResponse: (response: Response) => void = () => {};
    const fetchMock = mockFetch(
      () =>
        new Promise<Response>((resolve) => {
          resolveResponse = resolve;
        }),
    );

    renderConsole("/runs", consoleRoutes());

    expect(screen.getByText("Loading runs")).toBeTruthy();
    expect(screen.getByRole("status").getAttribute("aria-busy")).toBe("true");
    const [firstInput, firstInit] = fetchMock.mock.calls[0] ?? [];
    expect(fetchUrl(firstInput as RequestInfo | URL)).toBe("/v1/runs?limit=25&order=newest");
    expect(fetchAuthHeader(firstInit)).toBe(`Bearer ${TEST_API_KEY}`);

    resolveResponse(jsonResponse({ items: [regressionRun, passRun], next_cursor: null }));

    const table = await screen.findByRole("table", { name: "Runs" });
    expect(screen.getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual([
      "Run",
      "Verdict",
      "Candidate",
      "Scenarios",
      "Pass",
      "Regression",
      "Flaky",
      "Improved",
      "Created",
    ]);
    expect(screen.getByText("2 runs loaded")).toBeTruthy();

    const row = within(table).getByRole("row", { name: /refund-agent regression/ });
    const cells = within(row).getAllByRole("cell");
    expect(cells).toHaveLength(9);
    expect(cells[1]?.textContent).toBe("Regression");
    expect(cells[2]?.textContent).toBe("prompt-v2");
    expect(cells[3]?.textContent).toBe("2");
    expect(cells[4]?.textContent).toBe("1");
    expect(cells[5]?.textContent).toBe("1");
    expect(cells[6]?.textContent).toBe("0");
    expect(cells[7]?.textContent).toBe("0");
    expect(cells[8]?.textContent).toBe("Dec 22, 202610:00 UTC");
    expect(within(table).getByRole("row", { name: /refund-agent pass/ })).toBeTruthy();

    const link = within(table).getByRole("link", { name: "refund-agent regression" });
    expect(link.getAttribute("href")).toBe(`/runs/${RUN_ID}`);
    await user.click(link);
    expect(await screen.findByRole("heading", { name: "Run detail placeholder" })).toBeTruthy();
  });

  it("filters with server query params, clears an empty filter, and changes sort order", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    const fetchMock = mockFetch(async (input) => {
      const params = new URL(fetchUrl(input), "http://localhost").searchParams;
      if (params.get("verdict") === "regression") {
        return jsonResponse({ items: [], next_cursor: null });
      }
      return jsonResponse({ items: [regressionRun, passRun], next_cursor: null });
    });

    renderConsole("/runs", consoleRoutes());
    await screen.findByRole("table", { name: "Runs" });

    await user.click(screen.getByRole("button", { name: "Regression" }));
    expect(await screen.findByRole("heading", { name: "No runs match this filter" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Regression" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
    expect(lastParams(fetchMock).get("verdict")).toBe("regression");

    await user.click(screen.getByRole("button", { name: "Show all runs" }));
    await screen.findByRole("table", { name: "Runs" });
    expect(lastParams(fetchMock).get("verdict")).toBeNull();

    const sortTrigger = screen.getByRole("button", { name: "Sort runs" });
    sortTrigger.focus();
    await user.keyboard("{Enter}");
    await user.click(await screen.findByRole("menuitem", { name: /Oldest first/ }));

    await waitFor(() => {
      expect(lastParams(fetchMock).get("order")).toBe("oldest");
    });
    expect(screen.getByRole("button", { name: "Sort runs" }).textContent).toContain("Oldest first");
  });

  it("paginates with the cursor and appends results", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    const fetchMock = mockFetch(async (input) => {
      const params = new URL(fetchUrl(input), "http://localhost").searchParams;
      if (params.get("cursor") === "cursor_2") {
        return jsonResponse({ items: [passRun], next_cursor: null });
      }
      return jsonResponse({ items: [regressionRun], next_cursor: "cursor_2" });
    });

    renderConsole("/runs", consoleRoutes());
    await screen.findByRole("table", { name: "Runs" });
    expect(screen.getByText(/1 run loaded · more available/)).toBeTruthy();
    expect(screen.queryByText("refund-agent pass")).toBeNull();

    await user.click(screen.getByRole("button", { name: "Load more runs" }));

    expect(await screen.findByText("refund-agent pass")).toBeTruthy();
    expect(lastParams(fetchMock).get("cursor")).toBe("cursor_2");
    expect(screen.getByText("2 runs loaded")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Load more runs" })).toBeNull();
  });

  it("shows an empty state with CLI guidance and can reset a filter", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    mockFetch(async () => jsonResponse({ items: [], next_cursor: null }));

    renderConsole("/runs", consoleRoutes());

    expect(await screen.findByRole("heading", { name: "No runs yet" })).toBeTruthy();
    expect(screen.getByText(/bv compare/, { selector: "pre" })).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Regression" }));
    expect(await screen.findByRole("heading", { name: "No runs match this filter" })).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Show all runs" }));
    expect(await screen.findByRole("heading", { name: "No runs yet" })).toBeTruthy();
  });

  it("shows an error state with request id and retries", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    const fetchMock = mockFetch(async () => {
      if (fetchMock.mock.calls.length === 1) {
        return problemResponse(500, "Internal Server Error", {
          detail: "Database is unavailable.",
          requestId: "req_500",
        });
      }
      return jsonResponse({ items: [regressionRun], next_cursor: null });
    });

    renderConsole("/runs", consoleRoutes());

    expect(await screen.findByRole("heading", { name: "Couldn't load runs" })).toBeTruthy();
    expect(screen.getByText("Database is unavailable.")).toBeTruthy();
    expect(screen.getByText("Request req_500")).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Retry" }));

    expect(await screen.findByRole("table", { name: "Runs" })).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("returns to the connect screen when the API rejects the key", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    mockFetch(async () =>
      problemResponse(401, "Unauthorized", { detail: "Invalid or revoked API key." }),
    );

    renderConsole("/runs", consoleRoutes());

    expect(await screen.findByRole("heading", { name: "API key rejected" })).toBeTruthy();
    expect(screen.getAllByText("Invalid or revoked API key.").length).toBeGreaterThan(0);

    await user.click(screen.getByRole("button", { name: "Change API key" }));

    expect(await screen.findByRole("heading", { name: "Connect your project" })).toBeTruthy();
    expect(window.sessionStorage.getItem(API_KEY_STORAGE_KEY)).toBeNull();
  });
});
