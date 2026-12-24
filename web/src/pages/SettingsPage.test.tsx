import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { ProjectMember, ProviderSecret } from "../api/types";
import {
  fetchHeader,
  fetchUrl,
  jsonResponse,
  makeAuditEvent,
  makeMember,
  makeProjectSettings,
  makeProviderSecret,
  makePurgeReport,
  mockFetch,
  problemResponse,
  PROJECT_ID,
  renderConsole,
  sessionWithRole,
  TEST_CSRF_TOKEN,
  TEST_PROJECT,
  TEST_SESSION,
  TEST_USER,
  TEST_USER_ID,
} from "../test/console";
import SettingsPage from "./SettingsPage";

function settingsRoutes() {
  return <Route path="/settings" element={<SettingsPage />} />;
}

describe("SettingsPage", () => {
  it("shows project facts, validates and saves retention, and purges with a report", async () => {
    const user = userEvent.setup();
    let settings = makeProjectSettings();
    const fetchMock = mockFetch(async (input, init) => {
      const url = fetchUrl(input);
      const method = init?.method ?? "GET";
      if (url === "/v1/project/settings" && method === "GET") {
        return jsonResponse(settings);
      }
      if (url === "/v1/project/settings" && method === "PATCH") {
        expect(fetchHeader(init, "X-CSRF-Token")).toBe(TEST_CSRF_TOKEN);
        expect(fetchHeader(init, "X-BV-Project-ID")).toBe(PROJECT_ID);
        const body = JSON.parse(String(init?.body)) as { retention_days: number | null };
        settings = {
          ...settings,
          project: { ...settings.project, retention_days: body.retention_days },
          effective_retention_days: body.retention_days ?? 30,
        };
        return jsonResponse(settings);
      }
      if (url === "/v1/project/retention/purge" && method === "POST") {
        expect(fetchHeader(init, "X-CSRF-Token")).toBe(TEST_CSRF_TOKEN);
        expect(init?.body).toBeUndefined();
        return jsonResponse(makePurgeReport());
      }
      throw new Error(`Unexpected request ${method} ${url}`);
    });

    renderConsole("/settings", settingsRoutes());

    expect(await screen.findByRole("heading", { name: "Settings" })).toBeTruthy();
    expect(await screen.findByRole("heading", { name: "Project" })).toBeTruthy();
    expect(screen.getByText("Refund agent")).toBeTruthy();
    expect(screen.getByText("refund-agent")).toBeTruthy();
    expect(screen.getByText(PROJECT_ID)).toBeTruthy();
    expect(screen.getByText("30 days")).toBeTruthy();
    expect(screen.getByText("No project override.")).toBeTruthy();

    const retentionInput = screen.getByLabelText("Retention days");
    expect((retentionInput as HTMLInputElement).value).toBe("");
    await user.type(retentionInput, "0");
    await user.click(screen.getByRole("button", { name: "Save retention" }));
    expect(screen.getByText("Retention days must be between 1 and 3650.")).toBeTruthy();
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === "PATCH")).toHaveLength(0);

    await user.clear(retentionInput);
    await user.type(retentionInput, "14");
    await user.click(screen.getByRole("button", { name: "Save retention" }));

    expect(await screen.findByText("Retention window saved.")).toBeTruthy();
    expect(screen.getByText("14 days")).toBeTruthy();
    const patchCall = fetchMock.mock.calls.find(([, init]) => init?.method === "PATCH");
    expect(JSON.parse(String(patchCall?.[1]?.body))).toEqual({ retention_days: 14 });

    await user.click(screen.getByRole("button", { name: "Purge expired data" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Purge expired data now?")).toBeTruthy();
    expect(
      within(dialog).getByText(
        /Traces, runs and idempotency keys for Refund agent older than 14 days/,
      ),
    ).toBeTruthy();
    await user.click(within(dialog).getByRole("button", { name: "Purge expired data" }));

    expect(await screen.findByText("Expired data purged.")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    const report = screen.getByRole("region", { name: "Latest purge report" });
    expect(within(report).getByText("Latest project purge")).toBeTruthy();
    expect(within(report).getByText("Traces deleted").parentElement?.textContent).toContain("4");
    expect(within(report).getByText("Runs deleted").parentElement?.textContent).toContain("2");
    expect(
      within(report).getByText("Idempotency keys deleted").parentElement?.textContent,
    ).toContain("1");
    expect(within(report).queryByText("Audit events deleted")).toBeNull();
    expect(within(report).queryByText("Sessions deleted")).toBeNull();
  });

  it("engages the kill switch, validates spend limits, saves overrides, and clears them", async () => {
    const user = userEvent.setup();
    let settings = makeProjectSettings({
      project: {
        monthly_budget_usd: 100,
        max_cost_per_run_usd: 2,
        max_concurrent_runs: 4,
      },
    });
    const fetchMock = mockFetch(async (input, init) => {
      const url = fetchUrl(input);
      const method = init?.method ?? "GET";
      if (url === "/v1/project/settings" && method === "GET") {
        return jsonResponse(settings);
      }
      if (url === "/v1/project/settings" && method === "PATCH") {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        expect(fetchHeader(init, "X-CSRF-Token")).toBe(TEST_CSRF_TOKEN);
        settings = {
          ...settings,
          project: { ...settings.project, ...body },
          effective_max_concurrent_runs:
            typeof body.max_concurrent_runs === "number"
              ? body.max_concurrent_runs
              : (settings.project.max_concurrent_runs ?? 4),
        };
        return jsonResponse(settings);
      }
      throw new Error(`Unexpected request ${method} ${url}`);
    });

    renderConsole("/settings?tab=spend", settingsRoutes());

    expect(await screen.findByRole("heading", { name: "Kill switch" })).toBeTruthy();
    expect(screen.getByText("$12.50")).toBeTruthy();
    expect(screen.getByText(/\$100\.00 monthly budget · 12\.5% used/)).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Enable kill switch" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Enable the kill switch?")).toBeTruthy();
    await user.click(within(dialog).getByRole("button", { name: "Enable kill switch" }));

    expect(await screen.findByText("Engaged")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Turn off kill switch" })).toBeTruthy();
    const killCall = fetchMock.mock.calls.find(([, init]) => init?.method === "PATCH");
    expect(JSON.parse(String(killCall?.[1]?.body))).toEqual({ kill_switch: true });

    const budgetInput = screen.getByLabelText("Monthly budget (USD)");
    const runCapInput = screen.getByLabelText("Max cost per run (USD)");
    const concurrencyInput = screen.getByLabelText("Max concurrent runs");
    await user.clear(concurrencyInput);
    await user.type(concurrencyInput, "1.5");
    await user.click(screen.getByRole("button", { name: "Save spend controls" }));
    expect(screen.getByText("Max concurrent runs must be a whole number.")).toBeTruthy();
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === "PATCH")).toHaveLength(1);

    await user.clear(budgetInput);
    await user.type(budgetInput, "250.5");
    await user.clear(runCapInput);
    await user.type(runCapInput, "1.25");
    await user.clear(concurrencyInput);
    await user.type(concurrencyInput, "6");
    await user.click(screen.getByRole("button", { name: "Save spend controls" }));

    expect(await screen.findByText("Spend controls saved.")).toBeTruthy();
    const patchCalls = fetchMock.mock.calls.filter(([, init]) => init?.method === "PATCH");
    expect(JSON.parse(String(patchCalls[1]?.[1]?.body))).toEqual({
      monthly_budget_usd: 250.5,
      max_cost_per_run_usd: 1.25,
      max_concurrent_runs: 6,
    });
    expect(screen.getByText("6")).toBeTruthy();

    await user.clear(budgetInput);
    await user.clear(runCapInput);
    await user.clear(concurrencyInput);
    await user.click(screen.getByRole("button", { name: "Save spend controls" }));
    await waitFor(() => {
      expect(screen.getByText("No project monthly budget is set.")).toBeTruthy();
    });
    const clearedCalls = fetchMock.mock.calls.filter(([, init]) => init?.method === "PATCH");
    expect(JSON.parse(String(clearedCalls.at(-1)?.[1]?.body))).toEqual({
      monthly_budget_usd: null,
      max_cost_per_run_usd: null,
      max_concurrent_runs: null,
    });
  });

  it("adds, updates, protects the last owner, and removes project members", async () => {
    const user = userEvent.setup();
    let members: ProjectMember[] = [
      makeMember(),
      makeMember({
        user_id: "user-2",
        email: "viewer@example.com",
        name: "Val Viewer",
        role: "viewer",
      }),
    ];
    const fetchMock = mockFetch(async (input, init) => {
      const url = fetchUrl(input);
      const method = init?.method ?? "GET";
      if (url === "/v1/project/settings" && method === "GET") {
        return jsonResponse(makeProjectSettings());
      }
      if (url === "/v1/project/members" && method === "GET") {
        return jsonResponse({ items: members });
      }
      if (url === "/v1/project/members" && method === "POST") {
        expect(fetchHeader(init, "X-CSRF-Token")).toBe(TEST_CSRF_TOKEN);
        const body = JSON.parse(String(init?.body)) as { email: string; role: "viewer" };
        expect(body).toEqual({ email: "new@example.com", role: "viewer" });
        const created = makeMember({
          user_id: "user-3",
          email: body.email,
          name: "New Viewer",
          role: body.role,
        });
        members = [...members, created];
        return jsonResponse(created, { status: 201 });
      }
      if (url.startsWith("/v1/project/members/")) {
        const userId = decodeURIComponent(url.slice("/v1/project/members/".length));
        if (method === "PATCH") {
          const body = JSON.parse(String(init?.body)) as { role: ProjectMember["role"] };
          const target = members.find((member) => member.user_id === userId);
          if (!target) return problemResponse(404, "Not found");
          const updated = { ...target, role: body.role };
          members = members.map((member) => (member.user_id === userId ? updated : member));
          return jsonResponse(updated);
        }
        if (method === "DELETE") {
          expect(fetchHeader(init, "X-CSRF-Token")).toBe(TEST_CSRF_TOKEN);
          if (userId === TEST_USER_ID) {
            return problemResponse(409, "Conflict", {
              detail: "Cannot remove the last owner of a project.",
            });
          }
          members = members.filter((member) => member.user_id !== userId);
          return jsonResponse(null, { status: 204 });
        }
      }
      throw new Error(`Unexpected request ${method} ${url}`);
    });

    const { router } = renderConsole("/settings", settingsRoutes());

    await screen.findByRole("heading", { name: "Project" });
    await user.click(screen.getByRole("tab", { name: "Members" }));
    expect(router.state.location.search).toBe("?tab=members");

    const table = await screen.findByRole("table", { name: "Project members" });
    expect(within(table).getByText("Val Viewer")).toBeTruthy();
    expect(within(table).getByText("(you)")).toBeTruthy();

    await user.type(screen.getByLabelText("Email"), "new@example.com");
    await user.click(screen.getByRole("button", { name: "Role for new member" }));
    await user.click(await screen.findByRole("menuitemradio", { name: /Viewer ·/ }));
    await user.click(screen.getByRole("button", { name: "Add member" }));

    expect(await screen.findByText("new@example.com added as Viewer.")).toBeTruthy();
    expect(await screen.findByText("New Viewer")).toBeTruthy();
    expect((screen.getByLabelText("Email") as HTMLInputElement).value).toBe("");
    const postCall = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
    expect(JSON.parse(String(postCall?.[1]?.body))).toEqual({
      email: "new@example.com",
      role: "viewer",
    });

    await user.click(screen.getByRole("button", { name: "Change role for viewer@example.com" }));
    await user.click(await screen.findByRole("menuitemradio", { name: /Member ·/ }));
    expect(await screen.findByText("viewer@example.com is now Member.")).toBeTruthy();
    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: "Change role for viewer@example.com" }).textContent,
      ).toContain("Member");
    });

    await user.click(screen.getByRole("button", { name: "Remove owner@example.com" }));
    const selfDialog = await screen.findByRole("dialog");
    await user.click(within(selfDialog).getByRole("button", { name: "Remove member" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Cannot remove the last owner of a project.",
    );
    expect(screen.queryByRole("dialog")).toBeNull();

    await user.click(screen.getByRole("button", { name: "Remove new@example.com" }));
    const removeDialog = await screen.findByRole("dialog");
    expect(within(removeDialog).getByText("Remove member?")).toBeTruthy();
    await user.click(within(removeDialog).getByRole("button", { name: "Remove member" }));
    expect(await screen.findByText("new@example.com was removed from this project.")).toBeTruthy();
    await waitFor(() => {
      expect(screen.queryByText("New Viewer")).toBeNull();
    });
  });

  it("refreshes the session and leaves owner settings when an owner demotes themselves", async () => {
    const user = userEvent.setup();
    const fetchMock = mockFetch(async (input, init) => {
      const url = fetchUrl(input);
      const method = init?.method ?? "GET";
      if (url === "/v1/project/settings" && method === "GET") {
        return jsonResponse(makeProjectSettings());
      }
      if (url === "/v1/project/members" && method === "GET") {
        return jsonResponse({
          items: [
            makeMember(),
            makeMember({
              user_id: "user-2",
              email: "second@example.com",
              name: "Second Owner",
              role: "owner",
            }),
          ],
        });
      }
      if (url === `/v1/project/members/${TEST_USER_ID}` && method === "PATCH") {
        return jsonResponse(makeMember({ role: "member" }));
      }
      if (url === "/v1/auth/me" && method === "GET") {
        expect(fetchHeader(init, "X-BV-Project-ID")).toBe(PROJECT_ID);
        return jsonResponse({
          user: TEST_USER,
          projects: [{ ...TEST_PROJECT, role: "member" }],
          active_project_id: PROJECT_ID,
          role: "member",
          csrf_token: TEST_CSRF_TOKEN,
        });
      }
      throw new Error(`Unexpected request ${method} ${url}`);
    });

    renderConsole("/settings?tab=members", settingsRoutes(), { session: TEST_SESSION });

    await screen.findByRole("table", { name: "Project members" });
    await user.click(screen.getByRole("button", { name: "Change role for owner@example.com" }));
    await user.click(await screen.findByRole("menuitemradio", { name: /Member ·/ }));

    expect(await screen.findByRole("heading", { name: "Owner access required" })).toBeTruthy();
    expect(fetchMock.mock.calls.some(([input]) => fetchUrl(input) === "/v1/auth/me")).toBe(true);
  });

  it("saves a write-only provider secret, never renders it, and deletes it", async () => {
    const user = userEvent.setup();
    let secrets: ProviderSecret[] = [];
    const fetchMock = mockFetch(async (input, init) => {
      const url = fetchUrl(input);
      const method = init?.method ?? "GET";
      if (url === "/v1/project/settings" && method === "GET") {
        return jsonResponse(makeProjectSettings());
      }
      if (url === "/v1/project/provider-secrets" && method === "GET") {
        return jsonResponse({ items: secrets });
      }
      if (url === "/v1/project/provider-secrets/anthropic" && method === "PUT") {
        expect(fetchHeader(init, "X-CSRF-Token")).toBe(TEST_CSRF_TOKEN);
        const body = JSON.parse(String(init?.body)) as { label: string; secret: string };
        expect(body).toEqual({ label: "Prod key", secret: "sk-ant-super-secret" });
        const saved = makeProviderSecret({
          provider: "anthropic",
          label: body.label,
          key_version: 1,
        });
        secrets = [saved];
        return jsonResponse(saved);
      }
      if (url === "/v1/project/provider-secrets/anthropic" && method === "DELETE") {
        expect(fetchHeader(init, "X-CSRF-Token")).toBe(TEST_CSRF_TOKEN);
        secrets = [];
        return jsonResponse(null, { status: 204 });
      }
      throw new Error(`Unexpected request ${method} ${url}`);
    });

    renderConsole("/settings?tab=secrets", settingsRoutes());

    expect(await screen.findByRole("heading", { name: "Provider credentials" })).toBeTruthy();
    expect(await screen.findAllByText("Not configured")).toHaveLength(2);

    await user.click(screen.getByRole("button", { name: "Save credential" }));
    expect(screen.getByText("Enter a label for this credential.")).toBeTruthy();
    expect(screen.getByText("Paste the provider API key.")).toBeTruthy();
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === "PUT")).toHaveLength(0);

    await user.type(screen.getByLabelText("Label"), "Prod key");
    const secretInput = screen.getByLabelText("Secret");
    expect((secretInput as HTMLInputElement).type).toBe("password");
    await user.type(secretInput, "sk-ant-super-secret");
    await user.click(screen.getByRole("button", { name: "Save credential" }));

    expect(await screen.findByText("Prod key saved as key version 1.")).toBeTruthy();
    expect(screen.getByText("Configured · v1")).toBeTruthy();
    expect(screen.getByText(/Prod key · updated Dec 22, 2026/)).toBeTruthy();
    expect((screen.getByLabelText("Secret") as HTMLInputElement).value).toBe("");
    expect(document.body.textContent).not.toContain("sk-ant-super-secret");
    expect(screen.getByRole("button", { name: "Rotate credential" })).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Delete" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Delete provider credential?")).toBeTruthy();
    await user.click(within(dialog).getByRole("button", { name: "Delete credential" }));

    expect(await screen.findByText("Anthropic credential deleted.")).toBeTruthy();
    expect(screen.getAllByText("Not configured")).toHaveLength(2);
    expect(screen.queryByText("Configured · v1")).toBeNull();
  });

  it("surfaces provider-secret encryption failures without clearing the form", async () => {
    const user = userEvent.setup();
    mockFetch(async (input, init) => {
      const url = fetchUrl(input);
      const method = init?.method ?? "GET";
      if (url === "/v1/project/settings" && method === "GET") {
        return jsonResponse(makeProjectSettings());
      }
      if (url === "/v1/project/provider-secrets" && method === "GET") {
        return jsonResponse({ items: [] });
      }
      if (url === "/v1/project/provider-secrets/anthropic" && method === "PUT") {
        return problemResponse(503, "Service unavailable", {
          detail: "Provider secret encryption is not configured.",
        });
      }
      throw new Error(`Unexpected request ${method} ${url}`);
    });

    renderConsole("/settings?tab=secrets", settingsRoutes());

    await screen.findByRole("heading", { name: "Provider credentials" });
    await user.type(screen.getByLabelText("Label"), "Prod key");
    await user.type(screen.getByLabelText("Secret"), "sk-ant-super-secret");
    await user.click(screen.getByRole("button", { name: "Save credential" }));

    expect((await screen.findByRole("alert")).textContent).toBe(
      "Provider secret encryption is not configured.",
    );
    expect((screen.getByLabelText("Label") as HTMLInputElement).value).toBe("Prod key");
    expect(screen.queryByText("Configured · v1")).toBeNull();
  });

  it("lists audit events, loads more pages, filters by action, and shows an empty filter state", async () => {
    const user = userEvent.setup();
    const eventOne = makeAuditEvent();
    const eventTwo = makeAuditEvent({
      id: "0190f3a0-0000-7000-8000-000000000701",
      action: "member.added",
      target_type: "user",
      target_id: "0190f3a0-0000-7000-8000-000000000999",
      actor_type: "api_key",
      actor_user_id: null,
      actor_api_key_id: "0190f3a0-0000-7000-8000-000000000888",
      metadata: { role: "viewer" },
    });
    const filtered = makeAuditEvent({
      id: "0190f3a0-0000-7000-8000-000000000702",
      action: "provider_secret.updated",
      target_type: "provider_secret",
      target_id: "anthropic",
      metadata: { provider: "anthropic", key_version: 2 },
    });
    const fetchMock = mockFetch(async (input) => {
      const url = fetchUrl(input);
      if (url === "/v1/project/settings") return jsonResponse(makeProjectSettings());
      if (url.startsWith("/v1/project/audit")) {
        const params = new URL(url, "http://localhost").searchParams;
        const action = params.get("action");
        const cursor = params.get("cursor");
        if (action === "members.missing") {
          return jsonResponse({ items: [], next_cursor: null });
        }
        if (action === "provider_secret.updated") {
          return jsonResponse({ items: [filtered], next_cursor: null });
        }
        if (cursor === "cursor_2") {
          return jsonResponse({ items: [eventTwo], next_cursor: null });
        }
        return jsonResponse({ items: [eventOne], next_cursor: "cursor_2" });
      }
      throw new Error(`Unexpected request ${url}`);
    });

    renderConsole("/settings?tab=audit", settingsRoutes());

    const table = await screen.findByRole("table", { name: "Audit events" });
    expect(within(table).getByText("project.settings_updated")).toBeTruthy();
    expect(within(table).getByText("User 0190f3a0")).toBeTruthy();
    expect(within(table).getByText("project · 0190f3a0")).toBeTruthy();
    expect(within(table).getByText('{"changed_fields":["retention_days"]}')).toBeTruthy();
    expect(screen.getByText(/1 event loaded · more available/)).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Load more events" }));
    expect(await screen.findByText("member.added")).toBeTruthy();
    expect(screen.getByText("API key 0190f3a0")).toBeTruthy();
    expect(screen.getByText("2 events loaded")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Load more events" })).toBeNull();
    const cursorCall = fetchMock.mock.calls.find(([input]) =>
      fetchUrl(input).includes("cursor=cursor_2"),
    );
    expect(cursorCall).toBeDefined();

    await user.type(screen.getByLabelText("Action filter"), "provider_secret.updated");
    await user.click(screen.getByRole("button", { name: "Apply filter" }));
    expect(await screen.findByText("provider_secret.updated")).toBeTruthy();
    expect(screen.queryByText("project.settings_updated")).toBeNull();
    expect(screen.getByText("provider_secret · anthropic")).toBeTruthy();
    const filteredCall = fetchMock.mock.calls.find(([input]) =>
      fetchUrl(input).includes("action=provider_secret.updated"),
    );
    expect(filteredCall).toBeDefined();

    await user.clear(screen.getByLabelText("Action filter"));
    await user.type(screen.getByLabelText("Action filter"), "members.missing");
    await user.click(screen.getByRole("button", { name: "Apply filter" }));
    expect(await screen.findByRole("heading", { name: "No matching audit events" })).toBeTruthy();
    expect(screen.getByText(/No recorded actions match “members\.missing”/)).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Clear" }));
    expect(await screen.findByText("project.settings_updated")).toBeTruthy();
    expect((screen.getByLabelText("Action filter") as HTMLInputElement).value).toBe("");
  });

  it("blocks non-owners from reading settings data", () => {
    const fetchMock = mockFetch(async () => {
      throw new Error("Settings requests should not fire for non-owners");
    });

    renderConsole("/settings?tab=members", settingsRoutes(), {
      session: sessionWithRole("viewer"),
    });

    expect(screen.getByRole("heading", { name: "Owner access required" })).toBeTruthy();
    expect(screen.getByText(/visible to project owners/)).toBeTruthy();
    expect(screen.queryByRole("tab", { name: "Members" })).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
