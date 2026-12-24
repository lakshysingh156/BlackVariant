import { expect, test, type Page, type Route } from "@playwright/test";

import { E2E_CSRF_TOKEN, E2E_ME, E2E_PROJECT_ID, mockAuthenticatedSession } from "./auth";

const PROJECT_ID = E2E_PROJECT_ID;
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

test("signs in with email and password and returns to sign-in after sign out", async ({ page }) => {
  const errors = collectErrors(page);
  let signedIn = false;
  const seenProjects: (string | undefined)[] = [];

  await page.route("**/v1/auth/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.pathname === "/v1/auth/me") {
      if (signedIn) {
        await fulfillJson(route, E2E_ME);
      } else {
        await fulfillJson(route, problem(401, "Unauthorized", "Authentication required."), 401);
      }
      return;
    }
    if (url.pathname === "/v1/auth/public") {
      await fulfillJson(route, { enabled: false, project: null, role: "viewer" });
      return;
    }
    if (url.pathname === "/v1/auth/login" && request.method() === "POST") {
      const body = request.postDataJSON() as { email?: string; password?: string };
      if (body.email === "owner@e2e.test" && body.password === "correct-horse-1234") {
        signedIn = true;
        await fulfillJson(route, E2E_ME);
      } else {
        await fulfillJson(route, problem(401, "Unauthorized", "Invalid email or password."), 401);
      }
      return;
    }
    if (url.pathname === "/v1/auth/logout" && request.method() === "POST") {
      expect(request.headers()["x-csrf-token"]).toBe(E2E_CSRF_TOKEN);
      expect(request.headers()["x-bv-project-id"]).toBe(PROJECT_ID);
      signedIn = false;
      await fulfillJson(route, { ok: true });
      return;
    }
    await fulfillJson(route, problem(404, "Not Found", "Unknown auth route."), 404);
  });
  await page.route("**/v1/runs**", async (route) => {
    expect(route.request().headers()["authorization"]).toBeUndefined();
    seenProjects.push(route.request().headers()["x-bv-project-id"]);
    await fulfillJson(route, { items: [regressionSummary], next_cursor: null });
  });

  await page.goto("/runs");
  await expect(page.getByRole("heading", { name: "Sign in to Blackvariant" })).toBeVisible();
  await page.screenshot({ path: "test-results/sign-in-dark.png", fullPage: true });

  await page.getByLabel("Email").fill("owner@e2e.test");
  await page.getByLabel("Password").fill("wrong");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toContainText("Invalid email or password.");

  await page.getByLabel("Password").fill("correct-horse-1234");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Runs", level: 1 })).toBeVisible();
  await expect(page.getByRole("row", { name: /refund-agent regression/ })).toBeVisible();
  await expect(page.getByText("owner@e2e.test")).toBeVisible();
  expect(seenProjects.length).toBeGreaterThanOrEqual(1);
  expect(seenProjects.every((project) => project === PROJECT_ID)).toBe(true);
  expect(await page.evaluate(() => window.sessionStorage.length)).toBe(0);

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("heading", { name: "Sign in to Blackvariant" })).toBeVisible();
  await expect(page.getByText("Your session ended. Sign in again to continue.")).toHaveCount(0);
  const unexpectedErrors = errors.filter((message) => !message.includes("401 (Unauthorized)"));
  expect(unexpectedErrors).toEqual([]);
});

test("browses the public project read-only without an account", async ({ page }) => {
  const errors = collectErrors(page);
  const seenRunsHeaders: Record<string, string | undefined>[] = [];

  await page.route("**/v1/auth/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/v1/auth/me") {
      await fulfillJson(route, problem(401, "Unauthorized", "Authentication required."), 401);
      return;
    }
    if (url.pathname === "/v1/auth/public") {
      await fulfillJson(route, {
        enabled: true,
        project: {
          project_id: PROJECT_ID,
          name: "Refund agent",
          slug: "demo",
          role: "viewer",
        },
        role: "viewer",
      });
      return;
    }
    await fulfillJson(route, problem(404, "Not Found", "Unknown auth route."), 404);
  });
  await page.route("**/v1/runs**", async (route) => {
    const request = route.request();
    seenRunsHeaders.push(request.headers());
    await fulfillJson(route, { items: [regressionSummary], next_cursor: null });
  });

  await page.goto("/runs");
  await expect(page.getByRole("heading", { name: "Runs", level: 1 })).toBeVisible();
  await expect(page.getByRole("row", { name: /refund-agent regression/ })).toBeVisible();
  await expect(page.getByText("Read-only preview")).toBeVisible();
  await expect(page.getByText("Sign in to edit")).toBeVisible();
  await expect(page.getByRole("button", { name: "Sign out" })).toHaveCount(0);
  expect(seenRunsHeaders.length).toBeGreaterThanOrEqual(1);
  expect(seenRunsHeaders.every((headers) => headers["x-bv-project-id"] === PROJECT_ID)).toBe(true);
  expect(seenRunsHeaders.every((headers) => headers["authorization"] === undefined)).toBe(true);
  expect(await page.evaluate(() => window.sessionStorage.length)).toBe(0);

  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Sign in to Blackvariant" })).toBeVisible();
  await page.getByRole("button", { name: "Browse Refund agent read-only" }).click();
  await expect(page.getByRole("heading", { name: "Runs", level: 1 })).toBeVisible();
  await expect(page.getByRole("row", { name: /refund-agent regression/ })).toBeVisible();

  const unexpectedErrors = errors.filter((message) => !message.includes("401 (Unauthorized)"));
  expect(unexpectedErrors).toEqual([]);
});

test("browses runs, filters verdicts, and opens a run detail", async ({ page }) => {
  const errors = collectErrors(page);
  const seen: {
    path: string;
    project: string | undefined;
    authorization: string | undefined;
  }[] = [];

  await mockAuthenticatedSession(page);
  await page.route("**/v1/runs**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    seen.push({
      path: `${url.pathname}${url.search}`,
      project: request.headers()["x-bv-project-id"],
      authorization: request.headers()["authorization"],
    });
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
  expect(seen.every((entry) => entry.project === PROJECT_ID)).toBe(true);
  expect(seen.every((entry) => entry.authorization === undefined)).toBe(true);
  expect(errors).toEqual([]);
});

test("runs layout stays within the viewport at tablet width", async ({ page }) => {
  const errors = collectErrors(page);
  await page.setViewportSize({ width: 820, height: 900 });
  await mockAuthenticatedSession(page);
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
