import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import {
  fetchAuthHeader,
  fetchUrl,
  jsonResponse,
  makeRunDetail,
  makeVerdict,
  mockFetch,
  problemResponse,
  renderConsole,
  setStoredApiKey,
} from "../test/console";
import RunDetailPage from "./RunDetailPage";

const verdicts = [
  makeVerdict({
    id: "0190f3a0-0000-7000-8000-000000000101",
    scenario_id: "0190f3a0-0000-7000-8000-000000000201",
    scenario_name: "billing refund",
    scenario_version: 2,
    verdict: "pass",
    reason: "Pass rate unchanged at 5/5; baseline is stable.",
  }),
  makeVerdict({
    id: "0190f3a0-0000-7000-8000-000000000102",
    scenario_id: "0190f3a0-0000-7000-8000-000000000202",
    scenario_name: "cancel subscription",
    verdict: "regression",
    baseline_passed: 5,
    candidate_passed: 4,
    baseline_pass_rate: 1,
    candidate_pass_rate: 0.8,
    reason: "Pass rate dropped from 5/5 to 4/5 against a stable baseline.",
  }),
  makeVerdict({
    id: "0190f3a0-0000-7000-8000-000000000103",
    scenario_id: "0190f3a0-0000-7000-8000-000000000203",
    scenario_name: "retry policy",
    verdict: "flaky",
    baseline_passed: 3,
    candidate_passed: 5,
    baseline_pass_rate: 0.6,
    candidate_pass_rate: 1,
    flakiness_score: 0.96,
    noise_margin: 0.4321,
    reason:
      "Noise margin ±0.43 covers the observed pass-rate change; scenario is quarantined as flaky.",
  }),
  makeVerdict({
    id: "0190f3a0-0000-7000-8000-000000000104",
    scenario_id: "0190f3a0-0000-7000-8000-000000000204",
    scenario_name: "late refund",
    verdict: "improved",
    baseline_passed: 2,
    candidate_passed: 5,
    baseline_pass_rate: 0.4,
    candidate_pass_rate: 1,
    flakiness_score: 0.96,
    noise_margin: 0.4321,
    reason: "Pass rate rose to 5/5 from a flaky baseline; outside the noise margin ±0.43.",
  }),
];

const run = makeRunDetail({
  name: "checkout prompt v2",
  candidate: { name: "prompt-v2", description: "Tightens refund policy copy.", metadata: {} },
  verdicts,
});

function detailRoutes() {
  return (
    <>
      <Route path="/runs" element={<h1>Runs list placeholder</h1>} />
      <Route path="/runs/:runId" element={<RunDetailPage />} />
    </>
  );
}

describe("RunDetailPage", () => {
  it("shows a loading state, then the run summary and per-scenario verdicts", async () => {
    setStoredApiKey();
    const fetchMock = mockFetch(async () => jsonResponse(run));

    renderConsole(`/runs/${run.id}`, detailRoutes());

    expect(screen.getByText("Loading run")).toBeTruthy();
    expect(await screen.findByRole("heading", { name: "checkout prompt v2" })).toBeTruthy();
    expect(screen.getByText("Tightens refund policy copy.")).toBeTruthy();
    expect(
      screen.getByText("Blocks release: one or more scenarios regressed against the baseline."),
    ).toBeTruthy();
    expect(screen.getByText("prompt-v2 · created Dec 22, 2026, 10:00 UTC")).toBeTruthy();
    const [input, init] = fetchMock.mock.calls[0] ?? [];
    expect(fetchUrl(input as RequestInfo | URL)).toBe(`/v1/runs/${run.id}`);
    expect(fetchAuthHeader(init)).toBe("Bearer bv_test_key_1234");

    const table = screen.getByRole("table", { name: "Verdicts" });
    expect(screen.getByText("4 of 4 scenarios")).toBeTruthy();
    expect(within(table).getAllByRole("row")).toHaveLength(5);

    const passRow = within(table).getByRole("row", { name: /billing refund/ });
    expect(within(passRow).getByText("Pass")).toBeTruthy();
    expect(within(passRow).getByText("0190f3a0 · v2")).toBeTruthy();
    expect(within(passRow).getByText("stable baseline")).toBeTruthy();
    expect(
      within(passRow).getByText("Pass rate unchanged at 5/5; baseline is stable."),
    ).toBeTruthy();
    expect(within(passRow).getByRole("link", { name: "Compare" }).getAttribute("href")).toBe(
      `/runs/${run.id}/scenarios/0190f3a0-0000-7000-8000-000000000201`,
    );

    const regressionRow = within(table).getByRole("row", { name: /cancel subscription/ });
    expect(within(regressionRow).getByText("Regression")).toBeTruthy();
    expect(within(regressionRow).getByText("5/5")).toBeTruthy();
    expect(within(regressionRow).getByText("4/5")).toBeTruthy();
    expect(within(regressionRow).getByText("80%")).toBeTruthy();
    expect(within(regressionRow).getByText("0.00")).toBeTruthy();
    expect(
      within(regressionRow).getByText(
        "Pass rate dropped from 5/5 to 4/5 against a stable baseline.",
      ),
    ).toBeTruthy();

    const flakyRow = within(table).getByRole("row", { name: /retry policy/ });
    expect(within(flakyRow).getByText("60%")).toBeTruthy();
    expect(within(flakyRow).getByText("100%")).toBeTruthy();
    expect(within(flakyRow).getByText("0.96")).toBeTruthy();
    expect(within(flakyRow).getByText("noise ±0.43")).toBeTruthy();

    const improvedRow = within(table).getByRole("row", { name: /late refund/ });
    expect(within(improvedRow).getByText("Improved")).toBeTruthy();
    expect(within(improvedRow).getByText("40%")).toBeTruthy();
  });

  it("filters verdicts client-side without refetching", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    const fetchMock = mockFetch(async () => jsonResponse(run));

    renderConsole(`/runs/${run.id}`, detailRoutes());
    const table = await screen.findByRole("table", { name: "Verdicts" });

    await user.click(screen.getByRole("button", { name: "Flaky" }));
    expect(within(table).getByRole("row", { name: /retry policy/ })).toBeTruthy();
    expect(within(table).queryByRole("row", { name: /cancel subscription/ })).toBeNull();
    expect(screen.getByText("1 of 4 scenarios")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Flaky" }).getAttribute("aria-pressed")).toBe("true");

    await user.click(screen.getByRole("button", { name: "Improved" }));
    expect(within(table).getByRole("row", { name: /late refund/ })).toBeTruthy();
    expect(within(table).queryByRole("row", { name: /retry policy/ })).toBeNull();

    await user.click(screen.getByRole("button", { name: "Pass" }));
    expect(within(table).getByRole("row", { name: /billing refund/ })).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Regression" }));
    expect(within(table).getByRole("row", { name: /cancel subscription/ })).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "All" }));
    expect(within(table).getAllByRole("row")).toHaveLength(5);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("shows a filtered empty state and restores all verdicts", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    const singleRun = makeRunDetail({
      name: "single scenario run",
      verdict: "pass",
      blocks_release: false,
      scenario_count: 1,
      pass_count: 1,
      regression_count: 0,
      flaky_count: 0,
      improved_count: 0,
      verdicts: [verdicts[0]!],
    });
    mockFetch(async () => jsonResponse(singleRun));

    renderConsole(`/runs/${singleRun.id}`, detailRoutes());
    await screen.findByRole("table", { name: "Verdicts" });

    await user.click(screen.getByRole("button", { name: "Regression" }));

    expect(screen.getByRole("heading", { name: "No regression verdicts" })).toBeTruthy();
    expect(screen.queryByRole("table", { name: "Verdicts" })).toBeNull();

    await user.click(screen.getByRole("button", { name: "Show all verdicts" }));
    expect(screen.getByRole("table", { name: "Verdicts" })).toBeTruthy();
    expect(screen.getByRole("row", { name: /billing refund/ })).toBeTruthy();
  });

  it("downloads the run verdicts as an authenticated CSV file", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    const csv = "run_name,scenario_name\ncheckout prompt v2,billing refund\n";
    const fetchMock = mockFetch(async (input) => {
      const url = fetchUrl(input as RequestInfo | URL);
      if (url.endsWith("/export.csv")) {
        return jsonResponse(null, { textBody: csv });
      }
      return jsonResponse(run);
    });
    const createObjectURL = vi.fn((blob: Blob) => {
      void blob;
      return "blob:bv-export";
    });
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, "createObjectURL", {
      value: createObjectURL,
      configurable: true,
      writable: true,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      value: revokeObjectURL,
      configurable: true,
      writable: true,
    });
    let clicked: { href: string; download: string } | null = null;
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      clicked = { href: this.href, download: this.download };
    });

    try {
      renderConsole(`/runs/${run.id}`, detailRoutes());
      await screen.findByRole("heading", { name: "checkout prompt v2" });

      await user.click(screen.getByRole("button", { name: "Export CSV" }));

      await waitFor(() => expect(clicked).not.toBeNull());
      expect(clicked).toEqual({
        href: "blob:bv-export",
        download: `blackvariant-run-${run.id}.csv`,
      });
      expect(createObjectURL).toHaveBeenCalledTimes(1);
      expect(createObjectURL.mock.calls[0]?.[0]).toBeInstanceOf(Blob);
      expect(revokeObjectURL).toHaveBeenCalledWith("blob:bv-export");
      const [input, init] = fetchMock.mock.calls[1] ?? [];
      expect(fetchUrl(input as RequestInfo | URL)).toBe(`/v1/runs/${run.id}/export.csv`);
      expect(fetchAuthHeader(init)).toBe("Bearer bv_test_key_1234");
    } finally {
      clickSpy.mockRestore();
      delete (URL as Partial<typeof URL>).createObjectURL;
      delete (URL as Partial<typeof URL>).revokeObjectURL;
    }
  });

  it("surfaces a CSV export failure without losing the run view", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    mockFetch(async (input) => {
      const url = fetchUrl(input as RequestInfo | URL);
      if (url.endsWith("/export.csv")) {
        return problemResponse(500, "Internal Server Error", {
          detail: "CSV export failed.",
        });
      }
      return jsonResponse(run);
    });

    renderConsole(`/runs/${run.id}`, detailRoutes());
    await screen.findByRole("heading", { name: "checkout prompt v2" });

    await user.click(screen.getByRole("button", { name: "Export CSV" }));

    expect((await screen.findByRole("alert")).textContent).toBe("CSV export failed.");
    expect(screen.getByRole("table", { name: "Verdicts" })).toBeTruthy();
  });

  it("shows a not-found state with a way back to runs", async () => {
    setStoredApiKey();
    const user = userEvent.setup();
    mockFetch(async () =>
      problemResponse(404, "Run Not Found", {
        detail: "No run with that id exists in this project.",
      }),
    );

    renderConsole(`/runs/missing-run`, detailRoutes());

    expect(await screen.findByRole("heading", { name: "Run not found" })).toBeTruthy();
    expect(
      screen.getByText("This run does not exist in the connected project, or the id is wrong."),
    ).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Back to runs" }));

    expect(await screen.findByRole("heading", { name: "Runs list placeholder" })).toBeTruthy();
  });
});
