import { expect, test, type Page, type Route } from "@playwright/test";

import {
  E2E_CSRF_TOKEN,
  E2E_ME,
  E2E_PROJECT,
  E2E_PROJECT_ID,
  E2E_USER,
  mockAuthenticatedSession,
} from "./auth";

const CREATED_AT = "2026-12-22T10:00:00Z";

function makeSettings(overrides: Record<string, unknown> = {}) {
  return {
    project: {
      id: E2E_PROJECT_ID,
      name: E2E_PROJECT.name,
      slug: E2E_PROJECT.slug,
      kill_switch: false,
      monthly_budget_usd: 100,
      max_cost_per_run_usd: 2,
      retention_days: null,
      max_concurrent_runs: 4,
      created_at: "2026-12-20T09:00:00Z",
      updated_at: CREATED_AT,
      ...overrides,
    },
    effective_retention_days: 30,
    effective_max_concurrent_runs: 4,
    month_to_date_spend_usd: 12.5,
  };
}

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

async function installProjectRoutes(page: Page) {
  let settings = makeSettings();
  const mutations: {
    method: string;
    path: string;
    csrf: string | undefined;
    project: string | undefined;
    body: unknown;
  }[] = [];

  await page.route("**/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const method = request.method();
    if (url.pathname === "/v1/project/settings" && method === "GET") {
      await fulfillJson(route, settings);
      return;
    }
    if (method !== "GET") {
      mutations.push({
        method,
        path: `${url.pathname}${url.search}`,
        csrf: request.headers()["x-csrf-token"],
        project: request.headers()["x-bv-project-id"],
        body: request.postData() ? request.postDataJSON() : undefined,
      });
    }
    if (url.pathname === "/v1/project/settings" && method === "PATCH") {
      const body = request.postDataJSON() as Record<string, unknown>;
      settings = {
        ...settings,
        project: { ...settings.project, ...body },
        effective_retention_days:
          typeof body.retention_days === "number"
            ? body.retention_days
            : settings.effective_retention_days,
      };
      await fulfillJson(route, settings);
      return;
    }
    if (url.pathname === "/v1/project/retention/purge" && method === "POST") {
      await fulfillJson(route, {
        projects_scanned: 1,
        traces_deleted: 12,
        runs_deleted: 3,
        idempotency_keys_deleted: 2,
        audit_events_deleted: 4,
        sessions_deleted: 1,
      });
      return;
    }
    if (url.pathname === "/v1/project/members" && method === "GET") {
      await fulfillJson(route, {
        items: [
          {
            user_id: E2E_USER.id,
            email: E2E_USER.email,
            name: E2E_USER.name,
            role: "owner",
            created_at: "2026-12-20T09:00:00Z",
          },
          {
            user_id: "0190f3a0-0000-7000-8000-000000000901",
            email: "viewer@e2e.test",
            name: "Val Viewer",
            role: "viewer",
            created_at: "2026-12-21T09:00:00Z",
          },
        ],
      });
      return;
    }
    if (url.pathname === "/v1/project/provider-secrets" && method === "GET") {
      await fulfillJson(route, {
        items: [
          {
            provider: "anthropic",
            label: "Production key",
            key_version: 1,
            created_at: "2026-12-20T09:00:00Z",
            updated_at: CREATED_AT,
          },
        ],
      });
      return;
    }
    if (url.pathname === "/v1/project/audit" && method === "GET") {
      const action = url.searchParams.get("action");
      await fulfillJson(route, {
        items: action
          ? []
          : [
              {
                id: "0190f3a0-0000-7000-8000-000000000700",
                project_id: E2E_PROJECT_ID,
                actor_type: "user",
                actor_user_id: E2E_USER.id,
                actor_api_key_id: null,
                action: "project.settings_updated",
                target_type: "project",
                target_id: E2E_PROJECT_ID,
                metadata: { changed_fields: ["retention_days"] },
                request_id: "req_e2e_audit",
                created_at: CREATED_AT,
              },
            ],
        next_cursor: null,
      });
      return;
    }
    await fulfillJson(
      route,
      { type: "about:blank", title: "Not Found", status: 404, detail: "Unknown route." },
      404,
    );
  });
  await mockAuthenticatedSession(page);
  return { mutations };
}

test("owner manages retention, spend controls, members, credentials and audit log", async ({
  page,
}) => {
  const errors = collectErrors(page);
  const { mutations } = await installProjectRoutes(page);

  await page.goto("/settings");
  await expect(page.getByRole("heading", { name: "Settings", level: 1 })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Project", exact: true })).toBeVisible();
  await expect(page.getByText(E2E_PROJECT_ID)).toBeVisible();
  await expect(page.getByText("30 days")).toBeVisible();
  await page.screenshot({
    path: "test-results/settings-general-dark.png",
    fullPage: true,
    animations: "disabled",
  });

  await page.getByLabel("Retention days").fill("14");
  await page.getByRole("button", { name: "Save retention" }).click();
  await expect(page.getByText("Retention window saved.")).toBeVisible();
  await expect(page.getByText("14 days", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Purge expired data" }).click();
  const purgeDialog = page.getByRole("dialog");
  await expect(purgeDialog.getByText("Purge expired data now?")).toBeVisible();
  await purgeDialog.getByRole("button", { name: "Purge expired data" }).click();
  await expect(page.getByText("Expired data purged.")).toBeVisible();
  const report = page.getByRole("region", { name: "Latest purge report" });
  await expect(report.getByText("Traces deleted").locator("xpath=..")).toContainText("12");

  await page.getByRole("tab", { name: "Spend", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Kill switch" })).toBeVisible();
  await page.getByRole("button", { name: "Enable kill switch" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Enable kill switch" }).click();
  await expect(page.getByText("Engaged", { exact: true })).toBeVisible();
  await page.screenshot({
    path: "test-results/settings-spend-dark.png",
    fullPage: true,
    animations: "disabled",
  });

  await page.getByRole("tab", { name: "Members" }).click();
  const membersTable = page.getByRole("table", { name: "Project members" });
  await expect(membersTable.getByRole("row", { name: /viewer@e2e\.test/ })).toBeVisible();

  await page.getByRole("tab", { name: "Provider keys" }).click();
  await expect(page.getByRole("heading", { name: "Provider credentials" })).toBeVisible();
  await expect(page.getByText("Configured · v1")).toBeVisible();
  await expect(page.getByText(/Production key · updated Dec 22, 2026/)).toBeVisible();

  await page.getByRole("tab", { name: "Audit log" }).click();
  const auditTable = page.getByRole("table", { name: "Audit events" });
  await expect(auditTable.getByRole("row", { name: /project\.settings_updated/ })).toBeVisible();
  await expect(page.getByText(/changed_fields/)).toBeVisible();

  await page.getByLabel("Action filter").fill("members.missing");
  await page.getByRole("button", { name: "Apply filter" }).click();
  await expect(page.getByRole("heading", { name: "No matching audit events" })).toBeVisible();
  await page.getByRole("button", { name: "Clear" }).click();
  await expect(auditTable.getByRole("row", { name: /project\.settings_updated/ })).toBeVisible();
  await page.screenshot({
    path: "test-results/settings-audit-dark.png",
    fullPage: true,
    animations: "disabled",
  });

  const settingsMutation = mutations.find(
    (entry) => entry.path === "/v1/project/settings" && entry.method === "PATCH",
  );
  expect(settingsMutation?.csrf).toBe(E2E_CSRF_TOKEN);
  expect(settingsMutation?.project).toBe(E2E_PROJECT_ID);
  expect(
    mutations.some(
      (entry) =>
        entry.path === "/v1/project/settings" &&
        entry.body &&
        JSON.stringify(entry.body) === JSON.stringify({ kill_switch: true }),
    ),
  ).toBe(true);
  expect(mutations.every((entry) => entry.csrf === E2E_CSRF_TOKEN)).toBe(true);
  expect(mutations.every((entry) => entry.project === E2E_PROJECT_ID)).toBe(true);
  expect(errors).toEqual([]);
});

test("settings sections stay within the mobile viewport", async ({ page }) => {
  const errors = collectErrors(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await installProjectRoutes(page);

  await page.goto("/settings");
  await expect(page.getByRole("heading", { name: "Project", exact: true })).toBeVisible();

  for (const tab of ["General", "Spend", "Members", "Provider keys", "Audit log"]) {
    await page.getByRole("tab", { name: tab }).click();
    const overflow = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
    }));
    expect(overflow.scrollWidth).toBeLessThanOrEqual(overflow.clientWidth + 1);
  }

  await page.screenshot({
    path: "test-results/settings-mobile-dark.png",
    fullPage: true,
    animations: "disabled",
  });
  expect(errors).toEqual([]);
});

test("viewers see an owner-access gate without owner data requests", async ({ page }) => {
  const errors = collectErrors(page);
  const requested: string[] = [];
  await page.route("**/v1/**", async (route) => {
    const url = new URL(route.request().url());
    requested.push(url.pathname);
    if (url.pathname === "/v1/auth/me") {
      await fulfillJson(route, {
        ...E2E_ME,
        projects: [{ ...E2E_PROJECT, role: "viewer" }],
        role: "viewer",
      });
      return;
    }
    await fulfillJson(route, { type: "about:blank", title: "Not Found", status: 404 });
  });

  await page.goto("/settings");
  await expect(page.getByRole("heading", { name: "Owner access required" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Settings" })).toHaveCount(0);
  expect(requested.length).toBeGreaterThanOrEqual(1);
  expect(requested.every((path) => path === "/v1/auth/me")).toBe(true);
  expect(errors).toEqual([]);
});
