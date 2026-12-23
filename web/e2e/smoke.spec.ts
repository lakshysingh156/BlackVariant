import { expect, test } from "@playwright/test";

test("design language sheet renders in both themes without console errors", async ({ page }) => {
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") {
      errors.push(message.text());
    }
  });
  page.on("pageerror", (error) => {
    errors.push(error.message);
  });

  await page.goto("/__design");
  await expect(page.getByTestId("design-sheet")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Design language", level: 1 })).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

  const darkBg = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  expect(darkBg).toBe("rgb(16, 16, 18)");

  await page.screenshot({ path: "test-results/design-dark.png", fullPage: true });

  await page.getByRole("button", { name: "Switch to light theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  const lightBg = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  expect(lightBg).toBe("rgb(245, 245, 246)");
  const stored = await page.evaluate(() => window.localStorage.getItem("bv-theme"));
  expect(stored).toBe("light");

  await page.screenshot({ path: "test-results/design-light.png", fullPage: true });

  expect(errors).toEqual([]);
});

test("keyboard focus shows a visible outline", async ({ page }) => {
  await page.goto("/__design");
  await expect(page.getByTestId("design-sheet")).toBeVisible();

  await page.keyboard.press("Tab");
  await page.keyboard.press("Tab");
  const outline = await page.evaluate(() => {
    const element = document.activeElement;
    if (!element) return null;
    const style = getComputedStyle(element);
    return {
      tag: element.tagName,
      outlineStyle: style.outlineStyle,
      outlineWidth: style.outlineWidth,
      outlineColor: style.outlineColor,
    };
  });
  expect(outline).not.toBeNull();
  expect(outline?.outlineStyle).toBe("solid");
  expect(outline?.outlineWidth).toBe("2px");
  expect(outline?.outlineColor).not.toBe("rgba(0, 0, 0, 0)");
});

test("overlays open and close from the keyboard", async ({ page }) => {
  await page.goto("/__design");
  await page.getByRole("button", { name: "Open dialog" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Delete scenario" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
});
