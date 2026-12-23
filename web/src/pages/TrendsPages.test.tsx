import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router-dom";
import { describe, expect, it } from "vitest";

import {
  fetchAuthHeader,
  fetchUrl,
  jsonResponse,
  makeScenarioSummary,
  makeTrendPoint,
  makeTrendSummary,
  makeTrendTotals,
  mockFetch,
  problemResponse,
  renderConsole,
  RUN_ID,
  RUN_ID_TWO,
  SCENARIO_ID,
  SCENARIO_ID_TWO,
  setStoredApiKey,
  TEST_API_KEY,
} from "../test/console";
import ScenarioTrendsPage from "./ScenarioTrendsPage";
import TrendsPage from "./TrendsPage";

function trendsRoutes() {
  return (
    <>
      <Route path="/trends" element={<TrendsPage />} />
      <Route path="/scenarios" element={<h1>Scenarios placeholder</h1>} />
      <Route path="/scenarios/:scenarioId/trends" element={<h1>Scenario trends placeholder</h1>} />
      <Route path="/scenarios/:scenarioId" element={<h1>Scenario editor placeholder</h1>} />
    </>
  );
}

function scenarioTrendsRoutes() {
  return (
    <>
      <Route path="/scenarios/:scenarioId/trends" element={<ScenarioTrendsPage />} />
      <Route path="/scenarios" element={<h1>Scenarios placeholder</h1>} />
      <Route path="/scenarios/:scenarioId" element={<h1>Scenario editor placeholder</h1>} />
      <Route path="/runs/:runId" element={<h1>Run detail placeholder</h1>} />
    </>
  );
}

function lastParams(fetchMock: ReturnType<typeof mockFetch>): URLSearchParams {
  const call = fetchMock.mock.calls.at(-1);
  const url = new URL(fetchUrl(call?.[0] ?? ""), "http://localhost");
  return url.searchParams;
}

const regressionPoint = makeTrendPoint({
  verdict_id: "0190f3a0-0000-7000-8000-000000000304",
  run_id: RUN_ID,
  run_name: "suite-4",
  candidate_name: "prompt-v2",
  scenario_version: 3,
  verdict: "regression",
  blocks_release: true,
  repeats: 5,
  baseline_passed: 5,
  candidate_passed: 4,
  baseline_pass_rate: 1,
  candidate_pass_rate: 0.8,
  reason: "Pass rate dropped from 5/5 to 4/5 against a stable baseline.",
  created_at: "2026-12-22T10:00:00Z",
});

const passPoint = makeTrendPoint({
  verdict_id: "0190f3a0-0000-7000-8000-000000000303",
  run_id: RUN_ID_TWO,
  run_name: "suite-3",
  candidate_name: "prompt-v2",
  scenario_version: 3,
  verdict: "pass",
  reason: "Pass rate unchanged at 5/5; baseline is stable.",
  created_at: "2026-12-21T12:00:00Z",
});

const flakyPoint = makeTrendPoint({
  verdict_id: "0190f3a0-0000-7000-8000-000000000302",
  run_id: "0190f3a0-0000-7000-8000-000000000003",
  run_name: "suite-2",
  candidate_name: "prompt-v2",
  scenario_version: 2,
  verdict: "flaky",
  quarantined: true,
  baseline_passed: 3,
  candidate_passed: 5,
  baseline_pass_rate: 0.6,
  candidate_pass_rate: 1,
  flakiness_score: 0.96,
  noise_margin: 0.4321,
  reason:
    "Noise margin ±0.43 covers the observed pass-rate change; scenario is quarantined as flaky.",
  created_at: "2026-12-20T08:15:00Z",
});

const improvedPoint = makeTrendPoint({
  verdict_id: "0190f3a0-0000-7000-8000-000000000301",
  run_id: "0190f3a0-0000-7000-8000-000000000004",
  run_name: "suite-1",
  candidate_name: "prompt-v1",
  scenario_version: 2,
  verdict: "improved",
  baseline_passed: 2,
  candidate_passed: 5,
  baseline_pass_rate: 0.4,
  candidate_pass_rate: 1,
  flakiness_score: 0.96,
  noise_margin: 0.4321,
  reason: "Pass rate rose to 5/5 from a flaky baseline; outside the noise margin ±0.43.",
  created_at: "2026-12-19T09:30:00Z",
});

describe("TrendsPage", () => {
  it("shows tracked scenarios with latest verdict, totals, and a recent verdict strip", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    const first = makeTrendSummary({
      scenario: makeScenarioSummary({
        id: SCENARIO_ID,
        name: "billing refund",
        latest_version: 3,
        description: "Refunds delivered orders.",
      }),
      latest_at: "2026-12-22T10:00:00Z",
      total: 3,
      totals: makeTrendTotals({ pass_count: 2, regression_count: 1 }),
      latest: regressionPoint,
      recent: [
        regressionPoint,
        makeTrendPoint({ ...passPoint, run_name: "run-b", candidate_name: "prompt-v1" }),
        makeTrendPoint({ ...passPoint, run_name: "run-a", candidate_name: "prompt-v1" }),
      ],
    });
    const second = makeTrendSummary({
      scenario: makeScenarioSummary({
        id: SCENARIO_ID_TWO,
        name: "cancel subscription",
        tags: [],
        latest_version: 1,
      }),
      latest_at: "2026-12-21T09:30:00Z",
      total: 1,
      totals: makeTrendTotals({ pass_count: 1 }),
      latest: { ...passPoint, scenario_id: SCENARIO_ID_TWO, scenario_name: "cancel subscription" },
      recent: [
        { ...passPoint, scenario_id: SCENARIO_ID_TWO, scenario_name: "cancel subscription" },
      ],
    });
    let resolveResponse: (response: Response) => void = () => {};
    const fetchMock = mockFetch(
      () =>
        new Promise<Response>((resolve) => {
          resolveResponse = resolve;
        }),
    );

    renderConsole("/trends", trendsRoutes());

    expect(screen.getByText("Loading trends")).toBeTruthy();
    const [firstInput, firstInit] = fetchMock.mock.calls[0] ?? [];
    expect(fetchUrl(firstInput as RequestInfo | URL)).toBe("/v1/trends?limit=25");
    expect(fetchAuthHeader(firstInit)).toBe(`Bearer ${TEST_API_KEY}`);

    resolveResponse(jsonResponse({ items: [first, second], next_cursor: null }));

    const table = await screen.findByRole("table", { name: "Scenario trends" });
    expect(screen.getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual([
      "Scenario",
      "Latest verdict",
      "Latest run",
      "Pass",
      "Regression",
      "Flaky",
      "Improved",
      "Updated",
      "Edit",
    ]);
    expect(screen.getByText("2 scenarios tracked")).toBeTruthy();

    const refundRow = within(table).getByRole("row", { name: /billing refund/ });
    const cells = within(refundRow).getAllByRole("cell");
    expect(cells).toHaveLength(9);
    expect(
      within(refundRow).getByRole("link", { name: "billing refund" }).getAttribute("href"),
    ).toBe(`/scenarios/${SCENARIO_ID}/trends`);
    expect(within(refundRow).getByText("0190f3a0 · v3")).toBeTruthy();
    expect(cells[1]?.textContent).toBe("Regression5/5 → 4/5");
    expect(within(refundRow).getByText("suite-4").getAttribute("href")).toBe(`/runs/${RUN_ID}`);
    expect(within(refundRow).getByText("prompt-v2")).toBeTruthy();
    expect(cells[3]?.textContent).toBe("2");
    expect(cells[4]?.textContent).toBe("1");
    expect(cells[5]?.textContent).toBe("0");
    expect(cells[6]?.textContent).toBe("0");
    expect(cells[7]?.textContent).toBe("Dec 22, 202610:00 UTC");
    expect(within(refundRow).getByRole("link", { name: "Edit YAML" }).getAttribute("href")).toBe(
      `/scenarios/${SCENARIO_ID}`,
    );

    const strip = within(refundRow).getByRole("img", {
      name: "Verdict history for billing refund, oldest to newest: Pass · run-a · prompt-v1, Pass · run-b · prompt-v1, Regression · suite-4 · prompt-v2",
    });
    expect(strip.children).toHaveLength(3);
    expect(within(refundRow).getByText("3 verdicts")).toBeTruthy();

    const cancelRow = within(table).getByRole("row", { name: /cancel subscription/ });
    expect(cancelRow).toBeTruthy();
    expect(within(cancelRow).getByText("Dec 21, 2026")).toBeTruthy();

    await user.click(within(refundRow).getByRole("link", { name: "billing refund" }));
    expect(
      await screen.findByRole("heading", { name: "Scenario trends placeholder" }),
    ).toBeTruthy();
  });

  it("paginates tracked scenarios and returns to scenarios from the empty state", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    const first = makeTrendSummary({
      scenario: makeScenarioSummary({ id: SCENARIO_ID, name: "billing refund" }),
    });
    const second = makeTrendSummary({
      scenario: makeScenarioSummary({ id: SCENARIO_ID_TWO, name: "cancel subscription" }),
      latest_at: "2026-12-21T09:30:00Z",
    });
    const fetchMock = mockFetch(async (input) => {
      const params = new URL(fetchUrl(input), "http://localhost").searchParams;
      if (params.get("cursor") === "cursor_2") {
        return jsonResponse({ items: [second], next_cursor: null });
      }
      return jsonResponse({ items: [first], next_cursor: "cursor_2" });
    });

    renderConsole("/trends", trendsRoutes());
    await screen.findByRole("table", { name: "Scenario trends" });
    expect(screen.getByText(/1 scenario tracked · more available/)).toBeTruthy();
    expect(screen.queryByText("cancel subscription")).toBeNull();

    await user.click(screen.getByRole("button", { name: "Load more scenarios" }));

    expect(await screen.findByText("cancel subscription")).toBeTruthy();
    expect(lastParams(fetchMock).get("cursor")).toBe("cursor_2");
    expect(screen.getByText("2 scenarios tracked")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Load more scenarios" })).toBeNull();
  });

  it("shows an error with request id and retries into the empty state", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    const fetchMock = mockFetch(async () => {
      if (fetchMock.mock.calls.length === 1) {
        return problemResponse(500, "Internal Server Error", {
          detail: "Database is unavailable.",
          requestId: "req_500",
        });
      }
      return jsonResponse({ items: [], next_cursor: null });
    });

    renderConsole("/trends", trendsRoutes());

    expect(await screen.findByRole("heading", { name: "Couldn't load trends" })).toBeTruthy();
    expect(screen.getByText("Database is unavailable.")).toBeTruthy();
    expect(screen.getByText("Request req_500")).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Retry" }));

    expect(await screen.findByRole("heading", { name: "No verdict history yet" })).toBeTruthy();
    expect(screen.getByText(/bv compare/, { selector: "pre" })).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "View scenarios" }));
    expect(await screen.findByRole("heading", { name: "Scenarios placeholder" })).toBeTruthy();
  });
});

describe("ScenarioTrendsPage", () => {
  function scenarioSummary() {
    return makeScenarioSummary({
      id: SCENARIO_ID,
      name: "billing refund",
      description: "Refunds delivered orders.",
      tags: ["refund", "billing", "orders", "payments", "tier-1", "extra"],
      latest_version: 3,
    });
  }

  it("shows scenario totals, recent verdict strip, and full verdict history", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    let resolveResponse: (response: Response) => void = () => {};
    const fetchMock = mockFetch(
      () =>
        new Promise<Response>((resolve) => {
          resolveResponse = resolve;
        }),
    );

    renderConsole(`/scenarios/${SCENARIO_ID}/trends`, scenarioTrendsRoutes());

    expect(screen.getByText("Scenario trends")).toBeTruthy();
    expect(screen.getByText("Loading scenario trends")).toBeTruthy();
    const [firstInput, firstInit] = fetchMock.mock.calls[0] ?? [];
    expect(fetchUrl(firstInput as RequestInfo | URL)).toBe(
      `/v1/scenarios/${SCENARIO_ID}/trends?limit=25`,
    );
    expect(fetchAuthHeader(firstInit)).toBe(`Bearer ${TEST_API_KEY}`);

    resolveResponse(
      jsonResponse({
        scenario: scenarioSummary(),
        totals: makeTrendTotals({
          pass_count: 1,
          regression_count: 1,
          flaky_count: 1,
          improved_count: 1,
        }),
        total: 4,
        items: [regressionPoint, passPoint, flakyPoint, improvedPoint],
        next_cursor: null,
      }),
    );

    expect(await screen.findByRole("heading", { name: "billing refund" })).toBeTruthy();
    expect(screen.getByText("Refunds delivered orders.")).toBeTruthy();
    expect(screen.getByText("0190f3a0")).toBeTruthy();
    expect(screen.getByText("+1")).toBeTruthy();
    expect(screen.getByRole("link", { name: "All trends" }).getAttribute("href")).toBe("/trends");
    expect(screen.getByRole("link", { name: "Open scenario" }).getAttribute("href")).toBe(
      `/scenarios/${SCENARIO_ID}`,
    );

    expect(screen.getByText("Total verdicts")).toBeTruthy();
    expect(screen.getByText("Recent verdicts")).toBeTruthy();
    const strip = screen.getByRole("img", {
      name: "Recent verdicts for billing refund, oldest to newest: Improved · suite-1 · prompt-v1, Flaky · suite-2 · prompt-v2, Pass · suite-3 · prompt-v2, Regression · suite-4 · prompt-v2",
    });
    expect(strip.children).toHaveLength(4);
    expect(screen.getByText("4 verdicts, oldest to newest")).toBeTruthy();

    const table = screen.getByRole("table", { name: "Scenario verdict history" });
    expect(screen.getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual([
      "Verdict",
      "Run",
      "Baseline",
      "Candidate",
      "Flakiness",
      "Reason",
      "Created",
      "Evidence",
    ]);
    expect(within(table).getAllByRole("row")).toHaveLength(5);
    expect(screen.getByText("4 verdicts shown")).toBeTruthy();

    const regressionRow = within(table).getByRole("row", { name: /suite-4/ });
    const cells = within(regressionRow).getAllByRole("cell");
    expect(cells).toHaveLength(8);
    expect(cells[0]?.textContent).toBe("Regression");
    expect(within(regressionRow).getByRole("link", { name: "suite-4" }).getAttribute("href")).toBe(
      `/runs/${RUN_ID}`,
    );
    expect(within(regressionRow).getByText("prompt-v2 · v3")).toBeTruthy();
    expect(cells[2]?.textContent).toBe("5/5100%");
    expect(cells[3]?.textContent).toBe("4/580%");
    expect(cells[4]?.textContent).toBe("0.00stable baseline");
    expect(
      within(regressionRow).getByText(
        "Pass rate dropped from 5/5 to 4/5 against a stable baseline.",
      ),
    ).toBeTruthy();
    expect(cells[6]?.textContent).toBe("Dec 22, 202610:00 UTC");
    expect(within(regressionRow).getByRole("link", { name: "Compare" }).getAttribute("href")).toBe(
      `/runs/${RUN_ID}/scenarios/${SCENARIO_ID}`,
    );

    const flakyRow = within(table).getByRole("row", { name: /suite-2/ });
    expect(within(flakyRow).getByText("Flaky")).toBeTruthy();
    expect(within(flakyRow).getByText("0.96")).toBeTruthy();
    expect(within(flakyRow).getByText("noise ±0.43")).toBeTruthy();

    await user.click(within(regressionRow).getByRole("link", { name: "suite-4" }));
    expect(await screen.findByRole("heading", { name: "Run detail placeholder" })).toBeTruthy();
  });

  it("paginates older verdicts", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    const fetchMock = mockFetch(async (input) => {
      const params = new URL(fetchUrl(input), "http://localhost").searchParams;
      if (params.get("cursor") === "cursor_2") {
        return jsonResponse({
          scenario: scenarioSummary(),
          totals: makeTrendTotals({ pass_count: 2 }),
          total: 2,
          items: [passPoint],
          next_cursor: null,
        });
      }
      return jsonResponse({
        scenario: scenarioSummary(),
        totals: makeTrendTotals({ pass_count: 2 }),
        total: 2,
        items: [regressionPoint],
        next_cursor: "cursor_2",
      });
    });

    renderConsole(`/scenarios/${SCENARIO_ID}/trends`, scenarioTrendsRoutes());
    await screen.findByRole("table", { name: "Scenario verdict history" });
    expect(screen.getByText("1 verdict shown · older verdicts available")).toBeTruthy();
    expect(screen.queryByText("suite-3")).toBeNull();

    await user.click(screen.getByRole("button", { name: "Load older verdicts" }));

    expect(await screen.findByText("suite-3")).toBeTruthy();
    expect(lastParams(fetchMock).get("cursor")).toBe("cursor_2");
    expect(screen.getByText("2 verdicts shown")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Load older verdicts" })).toBeNull();
  });

  it("keeps loaded verdicts when loading an older page fails and retries in place", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    let olderAttempts = 0;
    const fetchMock = mockFetch(async (input) => {
      const params = new URL(fetchUrl(input), "http://localhost").searchParams;
      if (params.get("cursor") === "cursor_2") {
        olderAttempts += 1;
        if (olderAttempts === 1) {
          return problemResponse(503, "Service Unavailable", {
            detail: "Database is warming up.",
          });
        }
        return jsonResponse({
          scenario: scenarioSummary(),
          totals: makeTrendTotals({ pass_count: 2 }),
          total: 2,
          items: [passPoint],
          next_cursor: null,
        });
      }
      return jsonResponse({
        scenario: scenarioSummary(),
        totals: makeTrendTotals({ pass_count: 2 }),
        total: 2,
        items: [regressionPoint],
        next_cursor: "cursor_2",
      });
    });

    renderConsole(`/scenarios/${SCENARIO_ID}/trends`, scenarioTrendsRoutes());
    await screen.findByRole("table", { name: "Scenario verdict history" });

    await user.click(screen.getByRole("button", { name: "Load older verdicts" }));

    const alert = await screen.findByRole("alert");
    expect(
      within(alert).getByText("Couldn't load older verdicts. Database is warming up."),
    ).toBeTruthy();
    expect(screen.getByText("suite-4")).toBeTruthy();
    expect(screen.getByRole("table", { name: "Scenario verdict history" })).toBeTruthy();

    await user.click(within(alert).getByRole("button", { name: "Retry" }));

    expect(await screen.findByText("suite-3")).toBeTruthy();
    expect(screen.queryByText(/Couldn't load older verdicts/)).toBeNull();
    expect(screen.getByText("2 verdicts shown")).toBeTruthy();
    expect(lastParams(fetchMock).get("cursor")).toBe("cursor_2");
    expect(olderAttempts).toBe(2);
  });

  it("shows an empty history state with CLI guidance and opens the scenario", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    mockFetch(async () =>
      jsonResponse({
        scenario: scenarioSummary(),
        totals: makeTrendTotals(),
        total: 0,
        items: [],
        next_cursor: null,
      }),
    );

    renderConsole(`/scenarios/${SCENARIO_ID}/trends`, scenarioTrendsRoutes());

    expect(await screen.findByRole("heading", { name: "billing refund" })).toBeTruthy();
    const section = screen.getByRole("region", { name: "Scenario verdicts" });
    expect(
      within(section).getByRole("heading", { name: "No verdicts for this scenario yet" }),
    ).toBeTruthy();
    expect(within(section).getByText(/bv compare/, { selector: "pre" })).toBeTruthy();

    await user.click(within(section).getByRole("button", { name: "Open scenario" }));
    expect(
      await screen.findByRole("heading", { name: "Scenario editor placeholder" }),
    ).toBeTruthy();
  });

  it("shows a not-found state for a missing scenario", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    mockFetch(async () =>
      problemResponse(404, "Scenario Not Found", {
        detail: "No scenario with that id exists in this project.",
      }),
    );

    renderConsole(`/scenarios/${SCENARIO_ID}/trends`, scenarioTrendsRoutes());

    expect(await screen.findByRole("heading", { name: "Scenario not found" })).toBeTruthy();
    expect(
      screen.getByText(
        "This scenario does not exist in this project. It may belong to another project or the link is out of date.",
      ),
    ).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Back to scenarios" }));
    expect(await screen.findByRole("heading", { name: "Scenarios placeholder" })).toBeTruthy();
  });
});
