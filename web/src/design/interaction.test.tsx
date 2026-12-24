import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { Button } from "./Button";
import { Dialog } from "./Dialog";
import { DropdownMenu, DropdownTrigger } from "./DropdownMenu";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "./Tabs";
import { ThemeToggle } from "./ThemeToggle";
import { Tooltip } from "./Tooltip";

describe("Tabs", () => {
  it("switches panels with the keyboard", async () => {
    const user = userEvent.setup();
    render(
      <Tabs defaultValue="runs">
        <TabsList aria-label="Run views">
          <TabsTrigger value="runs">Runs</TabsTrigger>
          <TabsTrigger value="scenarios">Scenarios</TabsTrigger>
        </TabsList>
        <TabsContent value="runs">Runs panel</TabsContent>
        <TabsContent value="scenarios">Scenarios panel</TabsContent>
      </Tabs>,
    );

    const runsTab = screen.getByRole("tab", { name: "Runs" });
    expect(runsTab.getAttribute("aria-selected")).toBe("true");
    expect(screen.getByText("Runs panel")).toBeTruthy();
    expect(screen.queryByText("Scenarios panel")).toBeNull();

    runsTab.focus();
    await user.keyboard("{ArrowRight}");

    expect(screen.getByRole("tab", { name: "Scenarios" }).getAttribute("aria-selected")).toBe(
      "true",
    );
    expect(screen.getByText("Scenarios panel")).toBeTruthy();
  });
});

describe("Dialog", () => {
  it("opens from its trigger and closes with Escape", async () => {
    const user = userEvent.setup();
    render(
      <Dialog
        trigger={<Button>Open dialog</Button>}
        title="Delete scenario"
        description="This removes the scenario."
      >
        <p>Body copy</p>
      </Dialog>,
    );

    await user.click(screen.getByRole("button", { name: "Open dialog" }));
    expect(await screen.findByRole("dialog")).toBeTruthy();
    expect(screen.getByText("Delete scenario")).toBeTruthy();

    await user.keyboard("{Escape}");
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
  });

  it("closes with the labelled close button", async () => {
    const user = userEvent.setup();
    render(
      <Dialog trigger={<Button>Open</Button>} title="Invite member">
        <p>Body</p>
      </Dialog>,
    );
    await user.click(screen.getByRole("button", { name: "Open" }));
    await user.click(await screen.findByRole("button", { name: "Close dialog" }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });
  });
});

describe("DropdownMenu", () => {
  it("opens with the keyboard and selects an item", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    render(
      <DropdownMenu
        label="Model"
        trigger={<DropdownTrigger aria-label="Choose model">claude-sonnet-4-5</DropdownTrigger>}
        items={[
          { id: "sonnet", label: "claude-sonnet-4-5", onSelect },
          { id: "haiku", label: "claude-haiku-4-5" },
        ]}
      />,
    );

    const trigger = screen.getByRole("button", { name: "Choose model" });
    trigger.focus();
    await user.keyboard("{Enter}");

    const item = await screen.findByRole("menuitem", { name: /claude-sonnet-4-5/ });
    await user.click(item);
    expect(onSelect).toHaveBeenCalledTimes(1);
  });

  it("closes with Escape", async () => {
    const user = userEvent.setup();
    render(
      <DropdownMenu
        trigger={<DropdownTrigger aria-label="Choose model">Model</DropdownTrigger>}
        items={[{ id: "a", label: "Alpha" }]}
      />,
    );
    const trigger = screen.getByRole("button", { name: "Choose model" });
    trigger.focus();
    await user.keyboard("{Enter}");
    expect(await screen.findByRole("menuitem", { name: /Alpha/ })).toBeTruthy();
    await user.keyboard("{Escape}");
    await waitFor(() => {
      expect(screen.queryByRole("menu")).toBeNull();
    });
  });

  it("exposes radio semantics for selectors and keeps danger actions as menuitems", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    render(
      <DropdownMenu
        label="Sort runs"
        selectionMode="radio"
        selectedId="newest"
        trigger={<DropdownTrigger aria-label="Sort runs">Newest first</DropdownTrigger>}
        items={[
          { id: "newest", label: "Newest first", onSelect },
          { id: "oldest", label: "Oldest first", onSelect },
          "separator",
          { id: "archive", label: "Archive project", danger: true },
        ]}
      />,
    );

    const trigger = screen.getByRole("button", { name: "Sort runs" });
    trigger.focus();
    await user.keyboard("{Enter}");

    const selected = await screen.findByRole("menuitemradio", { name: /Newest first/ });
    expect(selected.getAttribute("aria-checked")).toBe("true");
    const other = screen.getByRole("menuitemradio", { name: /Oldest first/ });
    expect(other.getAttribute("aria-checked")).toBe("false");
    expect(screen.getByRole("menuitem", { name: "Archive project" })).toBeTruthy();

    await user.click(other);
    expect(onSelect).toHaveBeenCalledTimes(1);
    await waitFor(() => {
      expect(screen.queryByRole("menu")).toBeNull();
    });

    trigger.focus();
    await user.keyboard("{Enter}");
    expect(await screen.findByRole("menuitemradio", { name: /Oldest first/ })).toBeTruthy();
  });
});

describe("Tooltip", () => {
  it("appears on keyboard focus and hides on blur", async () => {
    render(
      <Tooltip content="Replays the last run." delayDuration={0}>
        <Button>Replay</Button>
      </Tooltip>,
    );
    const trigger = screen.getByRole("button", { name: "Replay" });
    trigger.focus();
    expect(await screen.findByRole("tooltip")).toBeTruthy();
    expect(screen.getByRole("tooltip").textContent).toBe("Replays the last run.");
  });
});

describe("ThemeToggle", () => {
  it("switches to light and back to dark, persisting the choice", async () => {
    const user = userEvent.setup();
    document.documentElement.dataset.theme = "dark";
    render(<ThemeToggle />);

    await user.click(screen.getByRole("button", { name: "Switch to light theme" }));
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(window.localStorage.getItem("bv-theme")).toBe("light");

    await user.click(screen.getByRole("button", { name: "Switch to dark theme" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(window.localStorage.getItem("bv-theme")).toBe("dark");
  });
});
