import { useQuery } from "@tanstack/react-query";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import { listRuns } from "../api/runs";
import type { AuthMeResponse } from "../api/types";
import type { AuthSession } from "../lib/auth";
import {
  fetchHeader,
  fetchUrl,
  jsonResponse,
  makeAuthSession,
  mockFetch,
  problemResponse,
  PROJECT_ID,
  PROJECT_ID_TWO,
  renderConsole,
  sessionWithRole,
  TEST_CSRF_TOKEN,
  TEST_PROJECT,
  TEST_PROJECT_TWO,
  TEST_SESSION,
  TEST_USER,
} from "../test/console";
import { AppShell } from "./AppShell";

function shellRoutes() {
  return (
    <Route element={<AppShell />}>
      <Route path="/runs" element={<h1>Runs content</h1>} />
    </Route>
  );
}

function meResponse(overrides: Partial<AuthMeResponse> = {}): AuthMeResponse {
  return {
    user: TEST_USER,
    projects: [TEST_PROJECT],
    active_project_id: PROJECT_ID,
    role: "owner",
    csrf_token: TEST_CSRF_TOKEN,
    ...overrides,
  };
}

function ExpiringContent() {
  useQuery({
    queryKey: ["runs", "expiry-probe"],
    queryFn: ({ signal }) => listRuns({ limit: 1 }, signal),
  });
  return <h1>Runs content</h1>;
}

describe("AppShell and session auth", () => {
  it("bootstraps anonymously, validates the login form, and signs in with a cookie session", async () => {
    const user = userEvent.setup();
    const fetchMock = mockFetch(async (input, init) => {
      const url = fetchUrl(input);
      if (url === "/v1/auth/me") {
        return problemResponse(401, "Unauthorized", { detail: "Authentication required." });
      }
      if (url === "/v1/auth/public") {
        return jsonResponse({ enabled: false, project: null, role: "viewer" });
      }
      if (url === "/v1/auth/login") {
        expect(init?.method).toBe("POST");
        expect(init?.credentials).toBe("include");
        expect(fetchHeader(init, "X-CSRF-Token")).toBeNull();
        expect(fetchHeader(init, "X-BV-Project-ID")).toBeNull();
        expect(fetchHeader(init, "Authorization")).toBeNull();
        const body = JSON.parse(String(init?.body)) as { email: string; password: string };
        if (body.password !== "correct-horse-1234") {
          return problemResponse(401, "Unauthorized", { detail: "Invalid email or password." });
        }
        expect(body).toEqual({ email: "owner@example.com", password: "correct-horse-1234" });
        return jsonResponse(meResponse());
      }
      throw new Error(`Unexpected request ${url}`);
    });

    renderConsole("/runs", shellRoutes(), { bootstrapAuth: true });

    expect(await screen.findByRole("heading", { name: "Sign in to Blackvariant" })).toBeTruthy();
    expect(screen.queryByText("Runs content")).toBeNull();

    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(screen.getByRole("alert").textContent).toBe("Enter your email address.");

    await user.type(screen.getByLabelText("Email"), "owner@example.com");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(screen.getByRole("alert").textContent).toBe("Enter your password.");

    await user.type(screen.getByLabelText("Password"), "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    const loginAlert = await screen.findByRole("alert");
    expect(loginAlert.textContent).toBe("Invalid email or password.");
    expect(loginAlert.id).not.toBe("");
    expect(screen.getByLabelText("Email").getAttribute("aria-describedby")).toBe(loginAlert.id);
    expect(screen.getByLabelText("Password").getAttribute("aria-describedby")).toBe(loginAlert.id);

    await user.clear(screen.getByLabelText("Password"));
    await user.type(screen.getByLabelText("Password"), "correct-horse-1234");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("heading", { name: "Runs content" })).toBeTruthy();
    expect(screen.getByText("Avery Owner")).toBeTruthy();
    expect(screen.getByText("owner@example.com")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Settings" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Runs" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByText("Refund agent")).toBeTruthy();

    expect(fetchMock).toHaveBeenCalledTimes(4);
    expect(window.sessionStorage.length).toBe(0);
    expect(window.localStorage.getItem("bv-active-project")).toBeNull();
  });

  it("signs out with CSRF protection and returns to the login screen", async () => {
    const user = userEvent.setup();
    const fetchMock = mockFetch(async (input, init) => {
      const url = fetchUrl(input);
      if (url === "/v1/auth/public") {
        return jsonResponse({ enabled: false, project: null, role: "viewer" });
      }
      expect(url).toBe("/v1/auth/logout");
      expect(init?.method).toBe("POST");
      expect(init?.credentials).toBe("include");
      expect(fetchHeader(init, "X-CSRF-Token")).toBe(TEST_CSRF_TOKEN);
      expect(fetchHeader(init, "X-BV-Project-ID")).toBe(PROJECT_ID);
      return jsonResponse({ ok: true });
    });

    renderConsole("/runs", shellRoutes(), { session: TEST_SESSION });

    expect(screen.getByRole("heading", { name: "Runs content" })).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Sign out" }));

    expect(await screen.findByRole("heading", { name: "Sign in to Blackvariant" })).toBeTruthy();
    expect(screen.queryByText("Runs content")).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(screen.queryByText("Your session ended. Sign in again to continue.")).toBeNull();
  });

  it("uses the server-selected project during bootstrap and stores no browser selection", async () => {
    const fetchMock = mockFetch(async (input, init) => {
      expect(fetchUrl(input)).toBe("/v1/auth/me");
      expect(fetchHeader(init, "X-BV-Project-ID")).toBeNull();
      expect(fetchHeader(init, "Authorization")).toBeNull();
      return jsonResponse(
        meResponse({
          projects: [TEST_PROJECT, TEST_PROJECT_TWO],
          active_project_id: PROJECT_ID_TWO,
          role: "member",
        }),
      );
    });

    renderConsole("/runs", shellRoutes(), { bootstrapAuth: true });

    expect(await screen.findByRole("heading", { name: "Runs content" })).toBeTruthy();
    expect(screen.getByText("Support triage")).toBeTruthy();
    expect(screen.getByText("Member")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Settings" })).toBeNull();
    expect(window.localStorage.getItem("bv-active-project")).toBeNull();
    expect(window.sessionStorage.length).toBe(0);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("switches projects, clears queries, and hides owner navigation for members", async () => {
    const user = userEvent.setup();
    const session: AuthSession = makeAuthSession({
      projects: [TEST_PROJECT, TEST_PROJECT_TWO],
      activeProjectId: PROJECT_ID,
    });
    mockFetch(async () => jsonResponse({ items: [], next_cursor: null }));

    const { queryClient } = renderConsole("/runs", shellRoutes(), { session });
    const clearSpy = vi.spyOn(queryClient, "clear");

    expect(screen.getByRole("link", { name: "Settings" })).toBeTruthy();
    const trigger = screen.getByRole("button", {
      name: "Switch project, current Refund agent",
    });
    await user.click(trigger);
    await user.click(await screen.findByRole("menuitemradio", { name: /Support triage · Member/ }));

    const switched = await screen.findByRole("button", {
      name: "Switch project, current Support triage",
    });
    expect(switched.textContent).toContain("Support triage");
    expect(screen.getByText("Member")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Settings" })).toBeNull();
    expect(window.localStorage.getItem("bv-active-project")).toBeNull();
    expect(window.sessionStorage.length).toBe(0);
    expect(clearSpy).toHaveBeenCalled();
  });

  it("shows viewer projects as read-only without the Settings link", () => {
    renderConsole("/runs", shellRoutes(), { session: sessionWithRole("viewer") });

    expect(screen.getByRole("heading", { name: "Runs content" })).toBeTruthy();
    expect(screen.getByText("Viewer")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Settings" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Sign in to Blackvariant" })).toBeNull();
  });

  it("shows a retryable error when bootstrap fails and recovers", async () => {
    const user = userEvent.setup();
    let calls = 0;
    const fetchMock = mockFetch(async (input) => {
      expect(fetchUrl(input)).toBe("/v1/auth/me");
      calls += 1;
      if (calls === 1) {
        return problemResponse(503, "Service unavailable", {
          detail: "Security services are temporarily unavailable.",
        });
      }
      return jsonResponse(meResponse());
    });

    renderConsole("/runs", shellRoutes(), { bootstrapAuth: true });

    expect(await screen.findByRole("heading", { name: "Sign in to Blackvariant" })).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain(
      "Security services are temporarily unavailable.",
    );

    await user.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByRole("heading", { name: "Runs content" })).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("blocks users with no project memberships and lets them sign out", async () => {
    const user = userEvent.setup();
    const fetchMock = mockFetch(async (input) => {
      const url = fetchUrl(input);
      if (url === "/v1/auth/public") {
        return jsonResponse({ enabled: false, project: null, role: "viewer" });
      }
      expect(url).toBe("/v1/auth/logout");
      return jsonResponse({ ok: true });
    });

    renderConsole("/runs", shellRoutes(), {
      session: makeAuthSession({ projects: [], activeProjectId: null }),
    });

    expect(screen.getByRole("heading", { name: "No project access yet" })).toBeTruthy();
    expect(screen.getByText(/owner@example\.com is signed in/)).toBeTruthy();
    expect(screen.queryByText("Runs content")).toBeNull();

    await user.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Sign in to Blackvariant" })).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("returns to sign-in with an expiry notice when an API request gets 401", async () => {
    const fetchMock = mockFetch(async (input) => {
      expect(fetchUrl(input)).toBe("/v1/runs?limit=1");
      return problemResponse(401, "Unauthorized", { detail: "Session expired." });
    });

    renderConsole(
      "/runs",
      <Route element={<AppShell />}>
        <Route path="/runs" element={<ExpiringContent />} />
      </Route>,
      { session: TEST_SESSION },
    );

    expect(await screen.findByText("Your session ended. Sign in again to continue.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Sign in to Blackvariant" })).toBeTruthy();
    expect(screen.queryByText("Runs content")).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("bootstraps into a read-only guest preview when public read is enabled", async () => {
    const user = userEvent.setup();
    const seen: {
      url: string;
      project: string | null;
      authorization: string | null;
      csrf: string | null;
    }[] = [];
    const fetchMock = mockFetch(async (input, init) => {
      const url = fetchUrl(input);
      seen.push({
        url,
        project: fetchHeader(init, "X-BV-Project-ID"),
        authorization: fetchHeader(init, "Authorization"),
        csrf: fetchHeader(init, "X-CSRF-Token"),
      });
      if (url === "/v1/auth/me") {
        return problemResponse(401, "Unauthorized", { detail: "Authentication required." });
      }
      if (url === "/v1/auth/public") {
        return jsonResponse({
          enabled: true,
          project: {
            project_id: PROJECT_ID,
            name: "Refund agent",
            slug: "refund-agent",
            role: "viewer",
          },
          role: "viewer",
        });
      }
      if (url === "/v1/runs?limit=1") {
        return jsonResponse({ items: [], next_cursor: null });
      }
      throw new Error(`Unexpected request ${url}`);
    });

    renderConsole(
      "/runs",
      <Route element={<AppShell />}>
        <Route path="/runs" element={<ExpiringContent />} />
      </Route>,
      { bootstrapAuth: true },
    );

    expect(await screen.findByRole("heading", { name: "Runs content" })).toBeTruthy();
    expect(screen.getByText("Read-only preview")).toBeTruthy();
    expect(screen.getByText("Sign in to edit")).toBeTruthy();
    expect(screen.getByText("Viewer")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Sign in" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Settings" })).toBeNull();

    const dataRequests = seen.filter((entry) => entry.url === "/v1/runs?limit=1");
    expect(dataRequests).toHaveLength(1);
    expect(dataRequests[0]?.project).toBe(PROJECT_ID);
    expect(dataRequests[0]?.authorization).toBeNull();
    expect(dataRequests[0]?.csrf).toBeNull();

    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("heading", { name: "Sign in to Blackvariant" })).toBeTruthy();
    const previewButton = screen.getByRole("button", {
      name: "Browse Refund agent read-only",
    });
    await user.click(previewButton);
    expect(await screen.findByRole("heading", { name: "Runs content" })).toBeTruthy();
    expect(fetchMock).toHaveBeenCalled();
  });

  it("returns to the read-only preview after sign out when public read is enabled", async () => {
    const user = userEvent.setup();
    const fetchMock = mockFetch(async (input, init) => {
      const url = fetchUrl(input);
      if (url === "/v1/auth/logout") {
        expect(init?.method).toBe("POST");
        expect(fetchHeader(init, "X-CSRF-Token")).toBe(TEST_CSRF_TOKEN);
        return jsonResponse({ ok: true });
      }
      if (url === "/v1/auth/public") {
        return jsonResponse({
          enabled: true,
          project: {
            project_id: PROJECT_ID,
            name: "Refund agent",
            slug: "refund-agent",
            role: "viewer",
          },
          role: "viewer",
        });
      }
      throw new Error(`Unexpected request ${url}`);
    });

    renderConsole("/runs", shellRoutes(), { session: TEST_SESSION });

    await user.click(screen.getByRole("button", { name: "Sign out" }));

    expect(await screen.findByText("Read-only preview")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Runs content" })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Sign in to Blackvariant" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
