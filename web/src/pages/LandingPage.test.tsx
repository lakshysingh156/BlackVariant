import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { LandingPage } from "./LandingPage";

function renderLandingPage() {
  return render(
    <MemoryRouter>
      <LandingPage />
    </MemoryRouter>,
  );
}

describe("LandingPage", () => {
  it("introduces the product, labels its sample output, and links into the console", () => {
    renderLandingPage();

    expect(
      screen.getByRole("heading", { name: /Ship the change\.\s*See what breaks\./i }),
    ).toBeTruthy();
    expect(screen.getByText("Illustrative data")).toBeTruthy();
    expect(screen.getByRole("table", { name: "Illustrative replay verdicts" })).toBeTruthy();
    expect(screen.getByRole("link", { name: /Create a workspace/ }).getAttribute("href")).toBe(
      "/signup",
    );
    const getStartedLinks = screen.getAllByRole("link", { name: /Get started/ });
    expect(getStartedLinks).toHaveLength(2);
    expect(getStartedLinks.every((link) => link.getAttribute("href") === "/signup")).toBe(true);
    expect(screen.getByRole("link", { name: "Sign in" }).getAttribute("href")).toBe("/login");
    expect(screen.getByTestId("console-backdrop")).toBeTruthy();
  });

  it("surfaces the product workflow, safety boundary, and implementation skills", () => {
    renderLandingPage();

    expect(screen.getByRole("heading", { name: "Replay in fake worlds" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: /cannot call production/i })).toBeTruthy();
    expect(screen.getByText("Security controls")).toBeTruthy();
    expect(screen.getByText("Statistical testing")).toBeTruthy();
  });

  it("switches the replay demo between verdict, trace, and CI views", async () => {
    const user = userEvent.setup();
    renderLandingPage();

    await user.click(screen.getByRole("tab", { name: "Tool trace" }));
    expect(screen.getByText("refund_order(amount=48.00)")).toBeTruthy();

    await user.click(screen.getByRole("tab", { name: "CI gate" }));
    expect(screen.getByText("REQUIRED CHECK")).toBeTruthy();
    expect(screen.getByText("junit.xml")).toBeTruthy();
  });

  it("explains verdicts and puts benchmark results in context", () => {
    renderLandingPage();

    expect(screen.getByRole("region", { name: "Verdict outcomes" })).toBeTruthy();
    expect(screen.getByText("Baseline quarantined")).toBeTruthy();
    expect(screen.getByText("Deterministic example agents · not live LLM traffic")).toBeTruthy();
  });

  it("provides an accessible collapsible navigation control for small screens", () => {
    renderLandingPage();

    const menuButton = screen.getByRole("button", { name: "Open navigation" });
    expect(menuButton.getAttribute("aria-expanded")).toBe("false");

    fireEvent.click(menuButton);
    expect(
      screen.getByRole("button", { name: "Close navigation" }).getAttribute("aria-expanded"),
    ).toBe("true");

    fireEvent.click(screen.getByRole("link", { name: "Product" }));
    expect(
      screen.getByRole("button", { name: "Open navigation" }).getAttribute("aria-expanded"),
    ).toBe("false");
  });

  it("keeps every section visible when scroll observation is unavailable", () => {
    renderLandingPage();

    const revealTargets = Array.from(document.querySelectorAll("[data-reveal]"));
    expect(revealTargets.length).toBeGreaterThan(0);
    expect(revealTargets.every((target) => target.getAttribute("data-visible") === "true")).toBe(
      true,
    );
  });
});
