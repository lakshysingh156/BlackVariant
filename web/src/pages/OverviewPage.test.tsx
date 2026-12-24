import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { AppShell } from "../components/AppShell";
import {
  fetchUrl,
  jsonResponse,
  makeRunSummary,
  makeScenarioSummary,
  mockFetch,
  renderConsole,
  RUN_ID,
} from "../test/console";
import OverviewPage from "./OverviewPage";

function overviewRoutes() {
  return (
    <Route element={<AppShell />}>
      <Route path="/overview" element={<OverviewPage />} />
      <Route path="/runs" element={<h1>Runs view</h1>} />
      <Route path="/runs/:runId" element={<h1>Run detail</h1>} />
      <Route path="/scenarios" element={<h1>Scenarios view</h1>} />
      <Route path="/trends" element={<h1>Trends view</h1>} />
    </Route>
  );
}

describe("OverviewPage & CommandPalette", () => {
  it("renders live release signal, recent activity, CLI tabs, and opens command palette", async () => {
    const user = userEvent.setup();
    const run = makeRunSummary({
      id: RUN_ID,
      name: "refund-prompt-v2",
      verdict: "regression",
      blocks_release: true,
      scenario_count: 2,
      pass_count: 1,
      regression_count: 1,
    });
    const scenario = makeScenarioSummary({ name: "Refund ORD-1001" });

    mockFetch((input) => {
      const url = new URL(fetchUrl(input), "http://localhost");
      if (url.pathname === "/v1/runs") {
        return Promise.resolve(jsonResponse({ items: [run], next_cursor: null }));
      }
      if (url.pathname === "/v1/trends") {
        return Promise.resolve(
          jsonResponse({
            items: [
              {
                scenario,
                latest_at: "2026-12-24T10:00:00Z",
                total: 1,
                totals: {
                  pass_count: 0,
                  regression_count: 1,
                  flaky_count: 0,
                  improved_count: 0,
                },
                latest: {
                  run_id: RUN_ID,
                  run_name: run.name,
                  candidate_name: "refund-prompt-v2",
                  verdict: "regression",
                  blocks_release: true,
                  repeats: 5,
                  baseline_passed: 5,
                  candidate_passed: 1,
                  baseline_pass_rate: 1.0,
                  candidate_pass_rate: 0.2,
                  flakiness_score: 0.0,
                  noise_margin: 0.0,
                  reason: "Regressed",
                  created_at: "2026-12-24T10:00:00Z",
                },
                recent: [],
              },
            ],
            next_cursor: null,
          }),
        );
      }
      return Promise.resolve(jsonResponse({}));
    });

    renderConsole("/overview", overviewRoutes());

    expect(await screen.findByRole("heading", { name: "Release confidence" })).toBeTruthy();
    expect(await screen.findByText("1 regression verdict needs review.")).toBeTruthy();
    expect(await screen.findByRole("link", { name: "refund-prompt-v2" })).toBeTruthy();
    expect(await screen.findByText("Refund ORD-1001")).toBeTruthy();

    // Switch CLI tab
    await user.click(screen.getByRole("button", { name: "Benchmark" }));
    expect(screen.getByText(/uv run bv benchmark/)).toBeTruthy();

    // Open Command Palette from sidebar trigger and filter to Trends
    await user.click(screen.getByRole("button", { name: "Open command palette" }));
    const searchInput = await screen.findByLabelText("Search commands");
    await user.type(searchInput, "Trends");
    await user.keyboard("{Enter}");
    expect(await screen.findByRole("heading", { name: "Trends view" })).toBeTruthy();
  });
});
