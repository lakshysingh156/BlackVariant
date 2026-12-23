import { expect, test, type Page, type Route } from "@playwright/test";

const API_KEY = "bv_e2e_key_1234";
const PROJECT_ID = "0190f3a0-0000-7000-8000-000000000000";
const RUN_ID = "0190f3a0-0000-7000-8000-000000000001";
const RUN_ID_PASS = "0190f3a0-0000-7000-8000-000000000002";
const CREATED_AT = "2026-12-22T10:00:00Z";

const baseSummary = {
  project_id: PROJECT_ID,
  repeats: 5,
  metadata: {},
  created_at: CREATED_AT,
  updated_at: CREATED_AT,
};

const regressionSummary = {
  ...baseSummary,
  id: RUN_ID,
  name: "refund-agent regression",
  verdict: "regression",
  blocks_release: true,
  scenario_count: 4,
  pass_count: 1,
  regression_count: 1,
  flaky_count: 1,
  improved_count: 1,
  candidate: { name: "prompt-v2", description: null, metadata: {} },
};

const passSummary = {
  ...baseSummary,
  id: RUN_ID_PASS,
  name: "refund-agent pass",
  verdict: "pass",
  blocks_release: false,
  scenario_count: 3,
  pass_count: 3,
  regression_count: 0,
  flaky_count: 0,
  improved_count: 0,
  candidate: { name: "tool-description-v2", description: null, metadata: {} },
};

const detail = {
  ...regressionSummary,
  candidate: {
    name: "prompt-v2",
    description: "Tightens refund policy copy.",
    metadata: {},
  },
  verdicts: [
    {
      id: "0190f3a0-0000-7000-8000-000000000101",
      run_id: RUN_ID,
      scenario_id: "0190f3a0-0000-7000-8000-000000000201",
      scenario_name: "billing refund",
      scenario_version: 2,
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
    },
    {
      id: "0190f3a0-0000-7000-8000-000000000102",
      run_id: RUN_ID,
      scenario_id: "0190f3a0-0000-7000-8000-000000000202",
      scenario_name: "cancel subscription",
      scenario_version: 1,
      verdict: "regression",
      repeats: 5,
      baseline_passed: 5,
      candidate_passed: 4,
      baseline_pass_rate: 1,
      candidate_pass_rate: 0.8,
      flakiness_score: 0,
      noise_margin: 0,
      reason: "Pass rate dropped from 5/5 to 4/5 against a stable baseline.",
      created_at: CREATED_AT,
      updated_at: CREATED_AT,
    },
    {
      id: "0190f3a0-0000-7000-8000-000000000103",
      run_id: RUN_ID,
      scenario_id: "0190f3a0-0000-7000-8000-000000000203",
      scenario_name: "retry policy",
      scenario_version: 1,
      verdict: "flaky",
      repeats: 5,
      baseline_passed: 3,
      candidate_passed: 5,
      baseline_pass_rate: 0.6,
      candidate_pass_rate: 1,
      flakiness_score: 0.96,
      noise_margin: 0.4321,
      reason:
        "Noise margin ±0.43 covers the observed pass-rate change; scenario is quarantined as flaky.",
      created_at: CREATED_AT,
      updated_at: CREATED_AT,
    },
    {
      id: "0190f3a0-0000-7000-8000-000000000104",
      run_id: RUN_ID,
      scenario_id: "0190f3a0-0000-7000-8000-000000000204",
      scenario_name: "late refund",
      scenario_version: 1,
      verdict: "improved",
      repeats: 5,
      baseline_passed: 2,
      candidate_passed: 5,
      baseline_pass_rate: 0.4,
      candidate_pass_rate: 1,
      flakiness_score: 0.96,
      noise_margin: 0.4321,
      reason: "Pass rate rose to 5/5 from a flaky baseline; outside the noise margin ±0.43.",
      created_at: CREATED_AT,
      updated_at: CREATED_AT,
    },
  ],
};

function collectErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") {
      errors.push(message.text());
    }
  });
  page.on("pageerror", (error) => {
    errors.push(error.message);
  });
  return errors;
}

async function fulfillJson(route: Route, body: unknown, status = 200) {
  await route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

function problem(status: number, title: string, detailText: string) {
  return {
    type: "about:blank",
    title,
    status,
    detail: detailText,
  };
}

test("connects with a project key and returns to connect after disconnect", async ({ page }) => {
  const errors = collectErrors(page);
  await page.route("**/v1/runs**", async (route) => {
    const auth = route.request().headers()["authorization"];
    if (auth === `Bearer ${API_KEY}`) {
      await fulfillJson(route, { items: [regressionSummary], next_cursor: null });
      return;
    }
    await fulfillJson(route, problem(401, "Unauthorized", "Invalid or revoked API key."), 401);
  });

  await page.goto("/runs");
  await expect(page.getByRole("heading", { name: "Connect your project" })).toBeVisible();
  await page.screenshot({ path: "test-results/connect-dark.png", fullPage: true });

  await page.getByLabel("Project API key").fill("bv_wrong");
  await page.getByRole("button", { name: "Connect" }).click();
  await expect(page.getByRole("alert")).toContainText("Invalid or revoked API key.");

  await page.getByLabel("Project API key").fill(API_KEY);
  await page.getByRole("button", { name: "Connect" }).click();
  await expect(page.getByRole("heading", { name: "Runs", level: 1 })).toBeVisible();
  await expect(page.getByRole("row", { name: /refund-agent regression/ })).toBeVisible();
  await expect(page.getByText("bv_e2e_k…1234")).toBeVisible();

  await page.getByRole("button", { name: "Disconnect" }).click();
  await expect(page.getByRole("heading", { name: "Connect your project" })).toBeVisible();
  const unexpectedErrors = errors.filter((message) => !message.includes("401 (Unauthorized)"));
  expect(unexpectedErrors).toEqual([]);
});

test("browses runs, filters verdicts, and opens a run detail", async ({ page }) => {
  const errors = collectErrors(page);
  const seen: { path: string; auth: string | undefined }[] = [];

  await page.addInitScript((key: string) => {
    window.sessionStorage.setItem("bv-api-key", key);
  }, API_KEY);

  await page.route("**/v1/runs**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    seen.push({ path: `${url.pathname}${url.search}`, auth: request.headers()["authorization"] });
    if (url.pathname === "/v1/runs") {
      const verdict = url.searchParams.get("verdict");
      const items =
        verdict === "regression" ? [regressionSummary] : [regressionSummary, passSummary];
      await fulfillJson(route, { items, next_cursor: null });
      return;
    }
    if (url.pathname === `/v1/runs/${RUN_ID}`) {
      await fulfillJson(route, detail);
      return;
    }
    await fulfillJson(route, problem(404, "Run Not Found", "Run not found."), 404);
  });

  await page.goto("/runs");
  await expect(page).toHaveURL(/\/runs$/);
  await expect(page.getByRole("heading", { name: "Runs", level: 1 })).toBeVisible();
  const runsTable = page.getByRole("table", { name: "Runs" });
  await expect(runsTable.getByRole("row", { name: /refund-agent regression/ })).toBeVisible();
  await expect(runsTable.getByRole("row", { name: /refund-agent pass/ })).toBeVisible();

  await page.screenshot({ path: "test-results/runs-list-dark.png", fullPage: true });

  const tableOverflow = await runsTable.locator("xpath=..").evaluate((element) => ({
    scrollWidth: element.scrollWidth,
    clientWidth: element.clientWidth,
  }));
  expect(tableOverflow.scrollWidth).toBeLessThanOrEqual(tableOverflow.clientWidth + 1);

  await page.getByRole("button", { name: "Switch to light theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.screenshot({
    path: "test-results/runs-list-light.png",
    fullPage: true,
    animations: "disabled",
  });
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

  await page.getByRole("button", { name: "Regression" }).click();
  await expect(page.getByText(/1 run loaded/)).toBeVisible();
  await expect(runsTable.getByRole("row", { name: /refund-agent pass/ })).toHaveCount(0);
  await expect(runsTable.getByRole("row", { name: /refund-agent regression/ })).toBeVisible();

  await page.getByRole("button", { name: "All" }).click();
  await expect(runsTable.getByRole("row", { name: /refund-agent pass/ })).toBeVisible();

  await runsTable.getByRole("link", { name: "refund-agent regression" }).click();
  await expect(page).toHaveURL(new RegExp(`/runs/${RUN_ID}$`));
  await expect(
    page.getByRole("heading", { name: "refund-agent regression", level: 1 }),
  ).toBeVisible();
  await expect(
    page.getByText("Blocks release: one or more scenarios regressed against the baseline."),
  ).toBeVisible();
  await expect(page.getByText("Tightens refund policy copy.")).toBeVisible();

  const verdictsTable = page.getByRole("table", { name: "Verdicts" });
  await expect(verdictsTable.getByRole("row", { name: /cancel subscription/ })).toBeVisible();
  await expect(verdictsTable.getByRole("row", { name: /retry policy/ })).toBeVisible();
  await expect(verdictsTable.getByRole("row", { name: /late refund/ })).toBeVisible();

  await page.screenshot({ path: "test-results/runs-detail-dark.png", fullPage: true });

  await page.getByRole("button", { name: "Flaky" }).click();
  await expect(page.getByText("1 of 4 scenarios")).toBeVisible();
  await expect(verdictsTable.getByRole("row", { name: /retry policy/ })).toBeVisible();
  await expect(verdictsTable.getByRole("row", { name: /cancel subscription/ })).toHaveCount(0);

  await page.getByRole("button", { name: "All" }).click();
  await expect(verdictsTable.getByRole("row", { name: /cancel subscription/ })).toBeVisible();

  expect(seen.length).toBeGreaterThanOrEqual(4);
  expect(seen.every((entry) => entry.auth === `Bearer ${API_KEY}`)).toBe(true);
  expect(errors).toEqual([]);
});

test("runs layout stays within the viewport at tablet width", async ({ page }) => {
  const errors = collectErrors(page);
  await page.setViewportSize({ width: 820, height: 900 });
  await page.addInitScript((key: string) => {
    window.sessionStorage.setItem("bv-api-key", key);
  }, API_KEY);
  await page.route("**/v1/runs**", async (route) => {
    await fulfillJson(route, { items: [regressionSummary, passSummary], next_cursor: null });
  });

  await page.goto("/runs");
  await expect(page.getByRole("heading", { name: "Runs", level: 1 })).toBeVisible();
  await expect(page.getByRole("row", { name: /refund-agent regression/ })).toBeVisible();

  const overflow = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  expect(overflow.scrollWidth).toBeLessThanOrEqual(overflow.clientWidth + 1);

  await page.screenshot({ path: "test-results/runs-tablet-dark.png" });
  expect(errors).toEqual([]);
});
