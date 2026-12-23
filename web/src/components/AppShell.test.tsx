import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { API_KEY_STORAGE_KEY } from "../lib/auth";
import {
  fetchAuthHeader,
  fetchUrl,
  jsonResponse,
  mockFetch,
  problemResponse,
  renderConsole,
  setStoredApiKey,
  TEST_API_KEY,
} from "../test/console";
import { AppShell } from "./AppShell";

function shellRoutes() {
  return (
    <Route element={<AppShell />}>
      <Route path="/runs" element={<h1>Runs content</h1>} />
    </Route>
  );
}

describe("AppShell and connection flow", () => {
  it("shows the connect screen without a stored key and validates empty input", async () => {
    const user = userEvent.setup();
    const fetchMock = mockFetch(async () => jsonResponse({ items: [], next_cursor: null }));

    renderConsole("/runs", shellRoutes());

    expect(screen.getByRole("heading", { name: "Connect your project" })).toBeTruthy();
    expect(screen.queryByText("Runs content")).toBeNull();

    await user.click(screen.getByRole("button", { name: "Connect" }));

    expect(screen.getByRole("alert").textContent).toBe("Enter a project API key.");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("rejects a bad key, connects with a valid key, and disconnects", async () => {
    const user = userEvent.setup();
    const fetchMock = mockFetch(async (input, init) => {
      const auth = fetchAuthHeader(init);
      if (auth === "Bearer bv_rejected") {
        return problemResponse(401, "Unauthorized", { detail: "Invalid or revoked API key." });
      }
      expect(auth).toBe(`Bearer ${TEST_API_KEY}`);
      expect(fetchUrl(input)).toBe("/v1/runs?limit=1");
      return jsonResponse({ items: [], next_cursor: null });
    });

    renderConsole("/runs", shellRoutes());

    const input = screen.getByLabelText("Project API key");
    await user.type(input, "bv_rejected");
    await user.click(screen.getByRole("button", { name: "Connect" }));

    expect((await screen.findByRole("alert")).textContent).toBe("Invalid or revoked API key.");
    expect(window.sessionStorage.getItem(API_KEY_STORAGE_KEY)).toBeNull();
    expect(screen.getByRole("heading", { name: "Connect your project" })).toBeTruthy();

    await user.clear(input);
    await user.type(input, TEST_API_KEY);
    expect(screen.queryByRole("alert")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Connect" }));

    expect(await screen.findByRole("heading", { name: "Runs content" })).toBeTruthy();
    expect(window.sessionStorage.getItem(API_KEY_STORAGE_KEY)).toBe(TEST_API_KEY);
    expect(screen.getByText("bv_test_…1234")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Runs" }).getAttribute("aria-current")).toBe("page");
    expect(fetchMock).toHaveBeenCalledTimes(2);

    await user.click(screen.getByRole("button", { name: "Disconnect" }));

    expect(await screen.findByRole("heading", { name: "Connect your project" })).toBeTruthy();
    expect(window.sessionStorage.getItem(API_KEY_STORAGE_KEY)).toBeNull();
  });

  it("restores a stored key on load without showing the connect screen", async () => {
    setStoredApiKey();
    const fetchMock = mockFetch(async () => jsonResponse({ items: [], next_cursor: null }));

    renderConsole("/runs", shellRoutes());

    expect(await screen.findByRole("heading", { name: "Runs content" })).toBeTruthy();
    expect(screen.getByText("bv_test_…1234")).toBeTruthy();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
