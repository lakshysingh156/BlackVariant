import type { Page } from "@playwright/test";

export const E2E_PROJECT_ID = "0190f3a0-0000-7000-8000-000000000000";
export const E2E_CSRF_TOKEN = "csrf_e2e_token_1234";
export const E2E_USER = {
  id: "0190f3a0-0000-7000-8000-000000000900",
  email: "owner@e2e.test",
  name: "Avery Owner",
  created_at: "2026-12-20T09:00:00Z",
};
export const E2E_PROJECT = {
  project_id: E2E_PROJECT_ID,
  name: "Refund agent",
  slug: "refund-agent",
  role: "owner",
};
export const E2E_ME = {
  user: E2E_USER,
  projects: [E2E_PROJECT],
  active_project_id: E2E_PROJECT_ID,
  role: "owner",
  csrf_token: E2E_CSRF_TOKEN,
};

export async function mockAuthenticatedSession(page: Page): Promise<void> {
  await page.route("**/v1/auth/me", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(E2E_ME),
    });
  });
}
