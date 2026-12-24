import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router-dom";
import { describe, expect, it } from "vitest";

import {
  fetchHeader,
  PROJECT_ID,
  fetchUrl,
  jsonResponse,
  makeScenarioSummary,
  mockFetch,
  problemResponse,
  renderConsole,
  SCENARIO_ID,
  SCENARIO_ID_TWO,
  sessionWithRole,
} from "../test/console";
import ScenariosPage from "./ScenariosPage";

function scenarioRoutes() {
  return (
    <>
      <Route path="/scenarios" element={<ScenariosPage />} />
      <Route path="/scenarios/:scenarioId" element={<h1>Scenario editor placeholder</h1>} />
      <Route path="/scenarios/:scenarioId/trends" element={<h1>Scenario trends placeholder</h1>} />
    </>
  );
}

function lastParams(fetchMock: ReturnType<typeof mockFetch>): URLSearchParams {
  const call = fetchMock.mock.calls.at(-1);
  const url = new URL(fetchUrl(call?.[0] ?? ""), "http://localhost");
  return url.searchParams;
}

const refundScenario = makeScenarioSummary({
  id: SCENARIO_ID,
  name: "billing refund",
  description: "Refunds delivered orders.",
  tags: ["refund", "billing", "orders", "payments", "tier-1"],
  latest_version: 3,
  updated_at: "2026-12-22T10:00:00Z",
});

const cancelScenario = makeScenarioSummary({
  id: SCENARIO_ID_TWO,
  name: "cancel subscription",
  description: null,
  tags: [],
  latest_version: 1,
  updated_at: "2026-12-21T09:30:00Z",
});

describe("ScenariosPage", () => {
  it("shows a loading state, then dense scenario rows with editor and trends links", async () => {
    const user = userEvent.setup();
    let resolveResponse: (response: Response) => void = () => {};
    const fetchMock = mockFetch(
      () =>
        new Promise<Response>((resolve) => {
          resolveResponse = resolve;
        }),
    );

    renderConsole("/scenarios", scenarioRoutes());

    expect(screen.getByText("Loading scenarios")).toBeTruthy();
    expect(screen.getByRole("status").getAttribute("aria-busy")).toBe("true");
    const [firstInput, firstInit] = fetchMock.mock.calls[0] ?? [];
    expect(fetchUrl(firstInput as RequestInfo | URL)).toBe("/v1/scenarios?limit=25&order=newest");
    expect(fetchHeader(firstInit, "X-BV-Project-ID")).toBe(PROJECT_ID);
    expect(fetchHeader(firstInit, "Authorization")).toBeNull();

    resolveResponse(jsonResponse({ items: [refundScenario, cancelScenario], next_cursor: null }));

    const table = await screen.findByRole("table", { name: "Scenarios" });
    expect(screen.getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual([
      "Scenario",
      "Tags",
      "Version",
      "Updated",
      "History",
    ]);
    expect(screen.getByText("2 scenarios loaded")).toBeTruthy();

    const refundRow = within(table).getByRole("row", { name: /billing refund/ });
    const cells = within(refundRow).getAllByRole("cell");
    expect(cells).toHaveLength(5);
    expect(cells[1]?.textContent).toBe("refundbillingorders+2");
    expect(cells[2]?.textContent).toBe("v3");
    expect(cells[3]?.textContent).toBe("Dec 22, 202610:00 UTC");
    expect(within(refundRow).getByText("+2").getAttribute("title")).toBe("payments, tier-1");
    expect(
      within(refundRow).getByRole("link", { name: "billing refund" }).getAttribute("href"),
    ).toBe(`/scenarios/${SCENARIO_ID}`);
    expect(within(refundRow).getByRole("link", { name: "Trends" }).getAttribute("href")).toBe(
      `/scenarios/${SCENARIO_ID}/trends`,
    );

    const cancelRow = within(table).getByRole("row", { name: /cancel subscription/ });
    expect(within(cancelRow).getByText("No tags")).toBeTruthy();
    expect(within(cancelRow).getByText("v1")).toBeTruthy();

    await user.click(within(refundRow).getByRole("link", { name: "billing refund" }));
    expect(
      await screen.findByRole("heading", { name: "Scenario editor placeholder" }),
    ).toBeTruthy();
  });

  it("filters by tag with server params and resets an empty filtered view", async () => {
    const user = userEvent.setup();
    const fetchMock = mockFetch(async (input) => {
      const params = new URL(fetchUrl(input), "http://localhost").searchParams;
      if (params.get("tag") === "billing") {
        return jsonResponse({ items: [], next_cursor: null });
      }
      return jsonResponse({ items: [refundScenario, cancelScenario], next_cursor: null });
    });

    renderConsole("/scenarios", scenarioRoutes());
    await screen.findByRole("table", { name: "Scenarios" });

    const tagTrigger = screen.getByRole("button", { name: "Filter by tag" });
    tagTrigger.focus();
    await user.keyboard("{Enter}");
    await user.click(await screen.findByRole("menuitemradio", { name: "billing" }));

    expect(await screen.findByRole("heading", { name: "No scenarios with this tag" })).toBeTruthy();
    expect(lastParams(fetchMock).get("tag")).toBe("billing");
    expect(screen.getByRole("button", { name: "Filter by tag" }).textContent).toContain(
      "Tag: billing",
    );

    await user.click(screen.getByRole("button", { name: "Show all scenarios" }));
    await screen.findByRole("table", { name: "Scenarios" });
    expect(lastParams(fetchMock).get("tag")).toBeNull();

    const sortTrigger = screen.getByRole("button", { name: "Sort scenarios" });
    sortTrigger.focus();
    await user.keyboard("{Enter}");
    await user.click(await screen.findByRole("menuitemradio", { name: /Oldest first/ }));
    await waitFor(() => {
      expect(lastParams(fetchMock).get("order")).toBe("oldest");
    });
  });

  it("paginates with the cursor and appends scenarios", async () => {
    const user = userEvent.setup();
    const fetchMock = mockFetch(async (input) => {
      const params = new URL(fetchUrl(input), "http://localhost").searchParams;
      if (params.get("cursor") === "cursor_2") {
        return jsonResponse({ items: [cancelScenario], next_cursor: null });
      }
      return jsonResponse({ items: [refundScenario], next_cursor: "cursor_2" });
    });

    renderConsole("/scenarios", scenarioRoutes());
    await screen.findByRole("table", { name: "Scenarios" });
    expect(screen.getByText(/1 scenario loaded · more available/)).toBeTruthy();
    expect(screen.queryByText("cancel subscription")).toBeNull();

    await user.click(screen.getByRole("button", { name: "Load more scenarios" }));

    expect(await screen.findByText("cancel subscription")).toBeTruthy();
    expect(lastParams(fetchMock).get("cursor")).toBe("cursor_2");
    expect(screen.getByText("2 scenarios loaded")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Load more scenarios" })).toBeNull();
  });

  it("shows an empty project state and an error state with retry", async () => {
    const user = userEvent.setup();
    const fetchMock = mockFetch(async () => {
      if (fetchMock.mock.calls.length === 1) {
        return jsonResponse({ items: [], next_cursor: null });
      }
      if (fetchMock.mock.calls.length === 2) {
        return problemResponse(500, "Internal Server Error", {
          detail: "Database is unavailable.",
          requestId: "req_500",
        });
      }
      return jsonResponse({ items: [refundScenario], next_cursor: null });
    });

    renderConsole("/scenarios", scenarioRoutes());

    expect(await screen.findByRole("heading", { name: "No scenarios yet" })).toBeTruthy();
    const listSection = screen.getByRole("region", { name: "Scenario list" });
    expect(
      within(listSection).getByRole("link", { name: "New scenario" }).getAttribute("href"),
    ).toBe("/scenarios/new");

    await user.click(within(listSection).getByRole("button", { name: "Refresh" }));
    expect(await screen.findByRole("heading", { name: "Couldn't load scenarios" })).toBeTruthy();
    expect(screen.getByText("Database is unavailable.")).toBeTruthy();
    expect(screen.getByText("Request req_500")).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("table", { name: "Scenarios" })).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("shows viewers a read-only state without creation actions", async () => {
    mockFetch(async () => jsonResponse({ items: [refundScenario], next_cursor: null }));

    renderConsole("/scenarios", scenarioRoutes(), { session: sessionWithRole("viewer") });

    const table = await screen.findByRole("table", { name: "Scenarios" });
    expect(within(table).getByText("billing refund")).toBeTruthy();
    expect(screen.getByText("Viewer · read-only")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "New scenario" })).toBeNull();
  });
});
