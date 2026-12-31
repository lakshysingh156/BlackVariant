import { useQuery } from "@tanstack/react-query";
import { screen, within } from "@testing-library/react";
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
  it("shows a clear workspace breadcrumb and command search in the global header", () => {
    renderConsole("/runs", shellRoutes());

    const header = screen.getByRole("banner");
    expect(within(header).getByText("Workspace")).toBeTruthy();
    expect(within(header).getByText("Runs")).toBeTruthy();
    expect(within(header).getByRole("button", { name: "Open command palette" })).toBeTruthy();
  });

  it("links only configured OAuth providers to their authorize endpoints", async () => {
    mockFetch(async (input) => {
      expect(fetchUrl(input)).toBe("/v1/auth/providers");
      return jsonResponse({ google: true, github: true, signup_enabled: true });
    });

    renderConsole(
      "/login",
      <Route element={<AppShell />}>
        <Route path="/login" element={null} />
      </Route>,
      { session: null },
    );

    expect(
      (await screen.findByRole("link", { name: "Continue with Google" })).getAttribute("href"),
    ).toBe("/v1/auth/oauth/google/authorize?intent=login");
    expect(screen.getByRole("link", { name: "Continue with GitHub" }).getAttribute("href")).toBe(
      "/v1/auth/oauth/github/authorize?intent=login",
    );
  });

  it("exposes provider signup only when the server allows new workspaces", async () => {
    mockFetch(async () => jsonResponse({ google: true, github: true, signup_enabled: true }));
    renderConsole(
      "/signup",
      <>
        <Route element={<AppShell />}>
          <Route path="/signup" element={null} />
          <Route path="/login" element={null} />
        </Route>
      </>,
      { session: null },
    );

    expect(
      (await screen.findByRole("link", { name: "Continue with Google" })).getAttribute("href"),
    ).toBe("/v1/auth/oauth/google/authorize?intent=signup");
    expect(screen.getByRole("link", { name: "Continue with GitHub" }).getAttribute("href")).toBe(
      "/v1/auth/oauth/github/authorize?intent=signup",
    );
    expect(screen.getByText(/private workspace/)).toBeTruthy();
  });

  it("explains account access and marks unconfigured social sign-in as unavailable", async () => {
    const user = userEvent.setup();
    mockFetch(async (input) => {
      expect(fetchUrl(input)).toBe("/v1/auth/providers");
      return jsonResponse({ google: false, github: false, signup_enabled: false });
    });
    renderConsole(
      "/signup",
      <>
        <Route element={<AppShell />}>
          <Route path="/signup" element={null} />
          <Route path="/login" element={null} />
        </Route>
      </>,
      { session: null },
    );

    expect(await screen.findByRole("heading", { name: "Request workspace access" })).toBeTruthy();
    expect(screen.getByText(/managed by workspace owners/)).toBeTruthy();

    await user.click(screen.getByRole("link", { name: "Back to sign in" }));
    expect(await screen.findByRole("heading", { name: "Sign in to Blackvariant" })).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Continue with Google" }).hasAttribute("disabled"),
    ).toBe(true);
    expect(
      screen.getByRole("button", { name: "Continue with GitHub" }).hasAttribute("disabled"),
    ).toBe(true);
    expect(
      screen.getByText("Google and GitHub sign-in aren’t configured for this server."),
    ).toBeTruthy();
  });

  it("explains cancelled signup and OAuth rate limits in the signup flow", async () => {
    mockFetch(async () => jsonResponse({ google: true, github: false, signup_enabled: true }));
    renderConsole(
      "/signup?auth_error=cancelled",
      <>
        <Route element={<AppShell />}>
          <Route path="/signup" element={null} />
          <Route path="/login" element={null} />
        </Route>
      </>,
      { session: null },
    );

    expect(await screen.findByRole("heading", { name: "Create your account" })).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toBe("Account creation was cancelled.");
  });

  it("can retry provider discovery when signup options fail to load", async () => {
    const user = userEvent.setup();
    let providerRequests = 0;
    mockFetch(async () => {
      providerRequests += 1;
      if (providerRequests === 1) {
        return problemResponse(503, "Unavailable", {
          detail: "Provider availability is unavailable.",
        });
      }
      return jsonResponse({ google: true, github: false, signup_enabled: true });
    });
    renderConsole(
      "/signup",
      <>
        <Route element={<AppShell />}>
          <Route path="/signup" element={null} />
          <Route path="/login" element={null} />
        </Route>
      </>,
      { session: null },
    );

    expect(await screen.findByText(/Could not confirm account creation options/)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Retry provider check" }));

    expect(await screen.findByRole("link", { name: "Continue with Google" })).toBeTruthy();
    expect(providerRequests).toBe(2);
  });

  it("shows a clear message when provider account creation is rate limited", async () => {
    mockFetch(async () => jsonResponse({ google: true, github: false, signup_enabled: true }));
    renderConsole(
      "/signup?auth_error=rate_limited",
      <>
        <Route element={<AppShell />}>
          <Route path="/signup" element={null} />
          <Route path="/login" element={null} />
        </Route>
      </>,
      { session: null },
    );

    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain("Too many account creation attempts");
  });

  it("shows server rate limits without losing the sign-in form", async () => {
    const user = userEvent.setup();
    mockFetch(async (input) => {
      if (fetchUrl(input) === "/v1/auth/me") {
        return problemResponse(401, "Unauthorized");
      }
      if (fetchUrl(input) === "/v1/auth/providers") {
        return jsonResponse({ google: false, github: false, signup_enabled: false });
      }
      return problemResponse(429, "Too Many Requests", {
        detail: "Too many login attempts. Try again later.",
      });
    });
    renderConsole(
      "/login",
      <>
        <Route element={<AppShell />}>
          <Route path="/login" element={null} />
        </Route>
      </>,
      { session: null },
    );

    await user.type(screen.getByLabelText("Email"), "owner@example.com");
    await user.type(screen.getByLabelText("Password"), "incorrect-password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect((await screen.findByRole("alert")).textContent).toBe(
      "Too many login attempts. Try again later.",
    );
    expect(screen.getByLabelText("Password")).toBeTruthy();
  });

  it("bootstraps anonymously, validates the login form, and signs in with a cookie session", async () => {
    const user = userEvent.setup();
    const fetchMock = mockFetch(async (input, init) => {
      const url = fetchUrl(input);
      if (url === "/v1/auth/me") {
        return problemResponse(401, "Unauthorized", { detail: "Authentication required." });
      }
      if (url === "/v1/auth/providers") {
        return jsonResponse({ google: false, github: false, signup_enabled: false });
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

    await user.type(screen.getByLabelText("Email"), " owner@example.com ");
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
      if (url === "/v1/auth/providers") {
        return jsonResponse({ google: false, github: false, signup_enabled: false });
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
    let bootstrapCalls = 0;
    const fetchMock = mockFetch(async (input) => {
      const url = fetchUrl(input);
      if (url === "/v1/auth/providers") {
        return jsonResponse({ google: false, github: false, signup_enabled: false });
      }
      expect(url).toBe("/v1/auth/me");
      bootstrapCalls += 1;
      if (bootstrapCalls === 1) {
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
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("blocks users with no project memberships and lets them sign out", async () => {
    const user = userEvent.setup();
    const fetchMock = mockFetch(async (input) => {
      const url = fetchUrl(input);
      if (url === "/v1/auth/providers") {
        return jsonResponse({ google: false, github: false, signup_enabled: false });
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
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});
