import { expect, test, type Route } from "@playwright/test";

import { E2E_PROJECT_ID, mockAuthenticatedSession } from "./auth";

const PROJECT_ID = E2E_PROJECT_ID;
const RUN_ID = "0190f3a0-0000-7000-8000-000000000001";
const SCENARIO_ID = "0190f3a0-0000-7000-8000-000000000301";
const CREATED_AT = "2026-12-22T10:00:00Z";

const STARTER_YAML = `scenario_version: 1
name: Refund ORD-1001
description: Customer asks for a full refund on a delivered order.
tags: [refund]
user_turns:
  - Please refund order ORD-1001
initial_state:
  orders:
    ORD-1001:
      order_id: ORD-1001
      amount_cents: 4999
      refunded_cents: 0
tools:
  get_order: read
  refund_order: write
simulation:
  strategy: exact
  unmatched: fail
checks:
  - type: tool_called
    name: get_order
    args: {order_id: ORD-1001}
  - type: tool_called
    name: refund_order
    args: {order_id: ORD-1001, amount_cents: 4999, reason: customer request}
    mode: exact
  - type: state_equals
    path: orders.ORD-1001.refunded_cents
    value: 4999
  - type: max_steps
    value: 6
  - type: answer_matches
    pattern: '^Refunded'
`;

const validation = {
  valid: true,
  kind: "ok",
  message: null,
  errors: [],
  summary: {
    name: "Refund ORD-1001",
    description: "Customer asks for a full refund on a delivered order.",
    tags: ["refund"],
    user_turns: 1,
    checks: 5,
    recorded_calls: 0,
    read_tools: ["get_order"],
    write_tools: ["refund_order"],
  },
};

function scenarioSummary(latestVersion: number) {
  return {
    id: SCENARIO_ID,
    project_id: PROJECT_ID,
    name: "Refund ORD-1001",
    description: "Customer asks for a full refund on a delivered order.",
    tags: ["refund"],
    latest_version: latestVersion,
    created_at: CREATED_AT,
    updated_at: CREATED_AT,
  };
}

function versionMeta(version: number) {
  return {
    version,
    schema_version: 1,
    source_trace_id: null,
    created_at: CREATED_AT,
  };
}

const trendPoint = {
  verdict_id: "0190f3a0-0000-7000-8000-000000000401",
  run_id: RUN_ID,
  run_name: "refund-agent-suite",
  candidate_name: "prompt-v2",
  scenario_id: SCENARIO_ID,
  scenario_name: "Refund ORD-1001",
  scenario_version: 2,
  verdict: "regression",
  blocks_release: true,
  quarantined: false,
  repeats: 5,
  baseline_passed: 5,
  candidate_passed: 4,
  baseline_pass_rate: 1,
  candidate_pass_rate: 0.8,
  flakiness_score: 0,
  noise_margin: 0,
  reason: "Pass rate dropped from 5/5 to 4/5 against a stable baseline.",
  created_at: CREATED_AT,
};

function comparison() {
  const baselineSteps = [
    {
      type: "model_call",
      index: 0,
      provider: "mock",
      model: "mock-1",
      messages: [],
      response: {
        role: "assistant",
        tool_calls: [{ id: "call_1", name: "get_order", arguments: { order_id: "ORD-1001" } }],
      },
    },
    {
      type: "tool_call",
      index: 1,
      name: "get_order",
      arguments: { order_id: "ORD-1001" },
      result: "delivered",
      status: "ok",
    },
    {
      type: "model_call",
      index: 2,
      provider: "mock",
      model: "mock-1",
      messages: [],
      response: {
        role: "assistant",
        tool_calls: [
          {
            id: "call_2",
            name: "refund_order",
            arguments: { order_id: "ORD-1001", amount_cents: 4999 },
          },
        ],
      },
    },
    {
      type: "tool_call",
      index: 3,
      name: "refund_order",
      arguments: { order_id: "ORD-1001", amount_cents: 4999 },
      result: 4999,
      status: "ok",
    },
  ];
  const candidateSteps = [
    baselineSteps[0],
    baselineSteps[1],
    {
      type: "model_call",
      index: 2,
      provider: "mock",
      model: "mock-1",
      messages: [],
      response: { role: "assistant", content: "I cannot process refunds." },
    },
  ];
  return {
    run: {
      id: RUN_ID,
      project_id: PROJECT_ID,
      name: "refund-agent-suite",
      verdict: "regression",
      blocks_release: true,
      scenario_count: 1,
      repeats: 5,
      pass_count: 0,
      regression_count: 1,
      flaky_count: 0,
      improved_count: 0,
      candidate: { name: "prompt-v2", description: null, metadata: {} },
      metadata: {},
      created_at: CREATED_AT,
      updated_at: CREATED_AT,
    },
    verdict: {
      id: "0190f3a0-0000-7000-8000-000000000402",
      run_id: RUN_ID,
      scenario_id: SCENARIO_ID,
      scenario_name: "Refund ORD-1001",
      scenario_version: 2,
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
    baseline: [
      {
        repeat_index: 0,
        status: "ok",
        passed: true,
        error: null,
        final_answer: "Refunded ORD-1001 in full.",
        step_count: 4,
        check_count: 2,
        cost_usd: 0.0125,
        latency_ms: 1250,
        checks: [
          {
            index: 0,
            type: "tool_called",
            passed: true,
            detail: "get_order called with order_id=ORD-1001",
          },
          {
            index: 1,
            type: "state_equals",
            passed: true,
            detail: "orders.ORD-1001.refunded_cents == 4999",
          },
        ],
        flags: [],
        steps: baselineSteps,
      },
    ],
    candidate: [
      {
        repeat_index: 0,
        status: "ok",
        passed: false,
        error: null,
        final_answer: "I cannot process refunds.",
        step_count: 3,
        check_count: 2,
        cost_usd: 0.007,
        latency_ms: 842.4,
        checks: [
          {
            index: 0,
            type: "tool_called",
            passed: true,
            detail: "get_order called with order_id=ORD-1001",
          },
          {
            index: 1,
            type: "state_equals",
            passed: false,
            detail: "orders.ORD-1001.refunded_cents was 0, expected 4999",
          },
        ],
        flags: [],
        steps: candidateSteps,
      },
    ],
  };
}

async function fulfillJson(route: Route, body: unknown, status = 200) {
  await route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

test("creates and versions a scenario, then inspects compare and trend screens", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));

  let currentYaml = STARTER_YAML;
  let latestVersion = 1;
  const versions = [versionMeta(1)];
  const requests: {
    method: string;
    path: string;
    body?: unknown;
    project: string | undefined;
  }[] = [];

  await page.route("**/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const method = request.method();
    const body = method === "POST" ? (request.postDataJSON() as { yaml?: string } | null) : null;
    requests.push({
      method,
      path: `${url.pathname}${url.search}`,
      body,
      project: request.headers()["x-bv-project-id"],
    });

    if (method === "POST" && url.pathname === "/v1/scenarios/validate") {
      await fulfillJson(route, validation);
      return;
    }
    if (method === "POST" && url.pathname === "/v1/scenarios") {
      currentYaml = body?.yaml ?? STARTER_YAML;
      await fulfillJson(
        route,
        {
          ...scenarioSummary(1),
          version: {
            ...versionMeta(1),
            scenario_id: SCENARIO_ID,
            yaml: currentYaml,
            scenario: { scenario_version: 1, name: "Refund ORD-1001" },
          },
        },
        201,
      );
      return;
    }
    if (method === "POST" && url.pathname === `/v1/scenarios/${SCENARIO_ID}/versions`) {
      currentYaml = body?.yaml ?? currentYaml;
      latestVersion = 2;
      versions.push(versionMeta(2));
      await fulfillJson(
        route,
        {
          ...versionMeta(2),
          scenario_id: SCENARIO_ID,
          yaml: currentYaml,
          scenario: { scenario_version: 1, name: "Refund ORD-1001" },
        },
        201,
      );
      return;
    }
    if (method === "GET" && url.pathname === "/v1/scenarios") {
      await fulfillJson(route, { items: [scenarioSummary(latestVersion)], next_cursor: null });
      return;
    }
    if (method === "GET" && url.pathname === `/v1/scenarios/${SCENARIO_ID}`) {
      await fulfillJson(route, {
        ...scenarioSummary(latestVersion),
        version: {
          ...versionMeta(latestVersion),
          scenario_id: SCENARIO_ID,
          yaml: currentYaml,
          scenario: { scenario_version: 1, name: "Refund ORD-1001" },
        },
      });
      return;
    }
    if (method === "GET" && url.pathname === `/v1/scenarios/${SCENARIO_ID}/versions`) {
      await fulfillJson(route, { items: [...versions].reverse() });
      return;
    }
    if (method === "GET" && url.pathname === `/v1/scenarios/${SCENARIO_ID}/trends`) {
      await fulfillJson(route, {
        scenario: scenarioSummary(latestVersion),
        totals: { pass_count: 0, regression_count: 1, flaky_count: 0, improved_count: 0 },
        total: 1,
        items: [trendPoint],
        next_cursor: null,
      });
      return;
    }
    if (method === "GET" && url.pathname === "/v1/trends") {
      await fulfillJson(route, {
        items: [
          {
            scenario: scenarioSummary(latestVersion),
            latest_at: CREATED_AT,
            total: 1,
            totals: { pass_count: 0, regression_count: 1, flaky_count: 0, improved_count: 0 },
            latest: trendPoint,
            recent: [trendPoint],
          },
        ],
        next_cursor: null,
      });
      return;
    }
    if (method === "GET" && url.pathname === `/v1/runs/${RUN_ID}/scenarios/${SCENARIO_ID}`) {
      await fulfillJson(route, comparison());
      return;
    }
    await fulfillJson(
      route,
      {
        type: "about:blank",
        title: "Not Found",
        status: 404,
        detail: `No mock for ${method} ${url.pathname}`,
      },
      404,
    );
  });
  await mockAuthenticatedSession(page);

  await page.goto("/scenarios");
  const skipLink = page.getByRole("link", { name: "Skip to content" });
  await expect(page.getByRole("heading", { name: "Scenarios", level: 1 })).toBeVisible();
  await expect(skipLink).toBeAttached();
  await expect(skipLink).not.toBeInViewport();
  await page.keyboard.press("Tab");
  await expect(skipLink).toBeFocused();
  await expect(skipLink).toBeInViewport();
  await page.keyboard.press("Enter");
  await expect(page.locator("#main-content")).toBeFocused();
  const scenariosTable = page.getByRole("table", { name: "Scenarios" });
  await expect(scenariosTable.getByRole("row", { name: /Refund ORD-1001/ })).toBeVisible();
  await page.screenshot({ path: "test-results/scenarios-list-dark.png", fullPage: true });

  await page.getByRole("link", { name: "New scenario" }).click();
  await expect(page).toHaveURL(/\/scenarios\/new$/);
  await expect(
    page.getByText(
      "Start from the template, adjust the YAML, and save version 1. Validation runs as you type.",
    ),
  ).toBeVisible();
  await expect(page.getByRole("heading", { name: "Refund ORD-1001", level: 1 })).toBeVisible();
  const validationCard = page.getByRole("region", { name: "Scenario validation" });
  await expect(validationCard.getByText("Valid", { exact: true })).toBeVisible();
  await expect(validationCard.getByText("Refund ORD-1001")).toBeVisible();
  await page.screenshot({ path: "test-results/scenario-editor-new-dark.png", fullPage: true });

  await page.getByRole("button", { name: "Save scenario" }).click();
  await expect(page).toHaveURL(new RegExp(`/scenarios/${SCENARIO_ID}$`));
  await expect(page.getByRole("heading", { name: "Refund ORD-1001", level: 1 })).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Version history" }).getByText("1 version"),
  ).toBeVisible();

  const editor = page.getByRole("textbox", { name: "Scenario YAML" });
  const editedYaml = `${STARTER_YAML}# reviewed for the v2 prompt\n`;
  await editor.fill(editedYaml);
  await expect(page.getByText("Unsaved changes")).toBeVisible();
  const saveVersion = page.getByRole("button", { name: "Save new version" });
  await expect(saveVersion).toBeEnabled();
  await saveVersion.click();
  await expect(
    page.getByText("Saved as version 2. Earlier versions stay immutable."),
  ).toBeVisible();
  await expect(page.getByRole("region", { name: "Version history" }).getByText("v2")).toBeVisible();
  await page.screenshot({ path: "test-results/scenario-editor-saved-dark.png", fullPage: true });

  await page.getByRole("button", { name: "Switch to light theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  const editorOverflow = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  expect(editorOverflow.scrollWidth).toBeLessThanOrEqual(editorOverflow.clientWidth + 1);
  await page.screenshot({ path: "test-results/scenario-editor-light.png", fullPage: true });
  await page.getByRole("button", { name: "Switch to dark theme" }).click();

  const dirtyYaml = `${editedYaml}# discarded draft\n`;
  await editor.fill(dirtyYaml);
  await page.getByRole("link", { name: "View trends" }).click();
  const discardDialog = page.getByRole("dialog", { name: "Discard unsaved changes?" });
  await expect(discardDialog).toBeVisible();
  await page.screenshot({
    path: "test-results/scenario-editor-discard-dialog.png",
    fullPage: true,
  });
  await discardDialog.getByRole("button", { name: "Stay on page" }).click();
  await expect(discardDialog).toBeHidden();
  await expect(editor).toHaveValue(dirtyYaml);
  await expect(page.getByText("Unsaved changes")).toBeVisible();
  await page.getByRole("link", { name: "View trends" }).click();
  await expect(discardDialog).toBeVisible();
  await discardDialog.getByRole("button", { name: "Discard changes" }).click();
  await expect(page).toHaveURL(new RegExp(`/scenarios/${SCENARIO_ID}/trends$`));
  await expect(page.getByRole("heading", { name: "Refund ORD-1001", level: 1 })).toBeVisible();
  const historyTable = page.getByRole("table", { name: "Scenario verdict history" });
  await expect(historyTable.getByRole("row", { name: /refund-agent-suite/ })).toBeVisible();
  await expect(
    page.getByRole("img", { name: /Recent verdicts for Refund ORD-1001/ }),
  ).toBeVisible();
  await page.screenshot({ path: "test-results/scenario-trends-dark.png", fullPage: true });

  await historyTable.getByRole("link", { name: "Compare" }).click();
  await expect(page).toHaveURL(new RegExp(`/runs/${RUN_ID}/scenarios/${SCENARIO_ID}$`));
  await expect(page.getByRole("heading", { name: "Refund ORD-1001", level: 1 })).toBeVisible();
  await expect(page.getByText(/This verdict blocks release\./)).toBeVisible();
  const checksTable = page.getByRole("table", { name: "Checks for selected repeats" });
  await expect(checksTable.getByRole("row", { name: /state_equals/ })).toBeVisible();
  const toolDiff = page.getByRole("list", { name: "Tool call sequence diff" });
  await expect(toolDiff).toContainText("Removed");
  await expect(toolDiff).toContainText("refund_order");
  const candidateSteps = page.getByRole("group", { name: "Candidate steps" });
  await candidateSteps.getByRole("button", { name: /#2.*Show payload/ }).click();
  await expect(candidateSteps.getByText(/"role": "assistant"/)).toBeVisible();
  const compareOverflow = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  expect(compareOverflow.scrollWidth).toBeLessThanOrEqual(compareOverflow.clientWidth + 1);
  await page.screenshot({ path: "test-results/compare-dark.png", fullPage: true });

  await page.getByRole("link", { name: "Scenario trends" }).click();
  await expect(page).toHaveURL(new RegExp(`/scenarios/${SCENARIO_ID}/trends$`));

  await page.getByRole("link", { name: "Trends", exact: true }).click();
  await expect(page).toHaveURL(/\/trends$/);
  const trendsTable = page.getByRole("table", { name: "Scenario trends" });
  await expect(trendsTable.getByRole("row", { name: /Refund ORD-1001/ })).toBeVisible();
  await expect(trendsTable.getByRole("row", { name: /Refund ORD-1001/ })).toContainText(
    "Regression",
  );

  const savedVersionRequest = requests.find(
    (entry) => entry.method === "POST" && entry.path === `/v1/scenarios/${SCENARIO_ID}/versions`,
  );
  expect((savedVersionRequest?.body as { yaml?: string } | undefined)?.yaml).toBe(editedYaml);
  expect(requests.some((entry) => entry.path === "/v1/scenarios?limit=25&order=newest")).toBe(true);
  expect(
    requests.filter((entry) => entry.method === "POST" && entry.path === "/v1/scenarios/validate")
      .length,
  ).toBeGreaterThanOrEqual(2);
  expect(requests.every((entry) => entry.project === PROJECT_ID)).toBe(true);
  expect(errors).toEqual([]);
});

test("scenario, compare and trend screens stay within tablet and mobile viewports", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));

  await page.route("**/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const method = request.method();
    if (method === "POST" && url.pathname === "/v1/scenarios/validate") {
      await fulfillJson(route, validation);
      return;
    }
    if (method === "GET" && url.pathname === "/v1/scenarios") {
      await fulfillJson(route, { items: [scenarioSummary(2)], next_cursor: null });
      return;
    }
    if (method === "GET" && url.pathname === `/v1/scenarios/${SCENARIO_ID}`) {
      await fulfillJson(route, {
        ...scenarioSummary(2),
        version: {
          ...versionMeta(2),
          scenario_id: SCENARIO_ID,
          yaml: STARTER_YAML,
          scenario: { scenario_version: 1, name: "Refund ORD-1001" },
        },
      });
      return;
    }
    if (method === "GET" && url.pathname === `/v1/scenarios/${SCENARIO_ID}/versions`) {
      await fulfillJson(route, { items: [versionMeta(2), versionMeta(1)] });
      return;
    }
    if (method === "GET" && url.pathname === `/v1/scenarios/${SCENARIO_ID}/trends`) {
      await fulfillJson(route, {
        scenario: scenarioSummary(2),
        totals: { pass_count: 0, regression_count: 1, flaky_count: 0, improved_count: 0 },
        total: 1,
        items: [trendPoint],
        next_cursor: null,
      });
      return;
    }
    if (method === "GET" && url.pathname === "/v1/trends") {
      await fulfillJson(route, {
        items: [
          {
            scenario: scenarioSummary(2),
            latest_at: CREATED_AT,
            total: 1,
            totals: { pass_count: 0, regression_count: 1, flaky_count: 0, improved_count: 0 },
            latest: trendPoint,
            recent: [trendPoint],
          },
        ],
        next_cursor: null,
      });
      return;
    }
    if (method === "GET" && url.pathname === `/v1/runs/${RUN_ID}/scenarios/${SCENARIO_ID}`) {
      await fulfillJson(route, comparison());
      return;
    }
    await fulfillJson(
      route,
      {
        type: "about:blank",
        title: "Not Found",
        status: 404,
        detail: `No mock for ${method} ${url.pathname}`,
      },
      404,
    );
  });
  await mockAuthenticatedSession(page);

  const assertPageFits = async (): Promise<void> => {
    const overflow = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
    }));
    expect(overflow.scrollWidth).toBeLessThanOrEqual(overflow.clientWidth + 1);
  };

  await page.setViewportSize({ width: 820, height: 900 });
  await page.goto("/scenarios");
  await expect(page.getByRole("table", { name: "Scenarios" })).toBeVisible();
  await assertPageFits();
  await page.screenshot({ path: "test-results/scenarios-tablet-dark.png", fullPage: true });

  await page.goto(`/runs/${RUN_ID}/scenarios/${SCENARIO_ID}`);
  await expect(page.getByRole("table", { name: "Checks for selected repeats" })).toBeVisible();
  await expect(page.getByRole("group", { name: "Candidate steps" })).toBeVisible();
  await assertPageFits();
  await page.screenshot({ path: "test-results/compare-tablet-dark.png", fullPage: true });

  await page.goto(`/scenarios/${SCENARIO_ID}/trends`);
  await expect(page.getByRole("table", { name: "Scenario verdict history" })).toBeVisible();
  await assertPageFits();

  await page.goto("/trends");
  await expect(page.getByRole("table", { name: "Scenario trends" })).toBeVisible();
  await assertPageFits();

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/scenarios");
  await expect(page.getByRole("table", { name: "Scenarios" })).toBeVisible();
  await assertPageFits();
  await page.screenshot({ path: "test-results/scenarios-mobile-dark.png", fullPage: true });

  await page.goto(`/runs/${RUN_ID}/scenarios/${SCENARIO_ID}`);
  await expect(page.getByRole("table", { name: "Checks for selected repeats" })).toBeVisible();
  await assertPageFits();

  await page.goto(`/scenarios/${SCENARIO_ID}`);
  await expect(page.getByRole("textbox", { name: "Scenario YAML" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Scenario validation" })).toBeVisible();
  await assertPageFits();
  await page.screenshot({ path: "test-results/scenario-editor-mobile-dark.png", fullPage: true });

  expect(errors).toEqual([]);
});
