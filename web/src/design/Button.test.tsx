import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { Button } from "./Button";

describe("Button", () => {
  it("defaults to a non-submitting secondary button", () => {
    render(<Button>Replay run</Button>);
    const button = screen.getByRole("button", { name: "Replay run" });
    expect(button.getAttribute("type")).toBe("button");
  });

  it("forwards clicks", async () => {
    const onClick = vi.fn();
    render(<Button onClick={onClick}>Compare</Button>);
    await userEvent.click(screen.getByRole("button", { name: "Compare" }));
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("does not fire clicks when disabled", async () => {
    const onClick = vi.fn();
    render(
      <Button disabled onClick={onClick}>
        Delete
      </Button>,
    );
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(onClick).not.toHaveBeenCalled();
  });

  it("blocks interaction and marks busy while loading", async () => {
    const onClick = vi.fn();
    render(
      <Button loading onClick={onClick}>
        Replaying
      </Button>,
    );
    const button = screen.getByRole("button", { name: "Replaying" });
    expect(button.getAttribute("aria-busy")).toBe("true");
    expect((button as HTMLButtonElement).disabled).toBe(true);
    await userEvent.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });

  it("supports submit buttons in forms", () => {
    render(<Button type="submit">Save</Button>);
    expect(screen.getByRole("button", { name: "Save" }).getAttribute("type")).toBe("submit");
  });
});
