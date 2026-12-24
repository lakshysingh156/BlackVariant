import { render, screen } from "@testing-library/react";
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

    expect(screen.getByRole("heading", { name: /Ship agent changes with evidence/i })).toBeTruthy();
    expect(screen.getByText("Example output")).toBeTruthy();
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
});
