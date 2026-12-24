import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { Badge } from "./Badge";
import { Field, Input } from "./Input";
import { TBody, Table, Td, Th, THead, Tr } from "./Table";

describe("Badge", () => {
  it("renders its label", () => {
    render(<Badge tone="success">Pass</Badge>);
    expect(screen.getByText("Pass")).toBeTruthy();
  });

  it("hides the dot from assistive tech", () => {
    const { container } = render(
      <Badge tone="danger" dot>
        Regression
      </Badge>,
    );
    expect(container.querySelectorAll('[aria-hidden="true"]').length).toBe(1);
  });
});

describe("Field and Input", () => {
  it("associates the label with the input", () => {
    render(
      <Field label="Project slug" hint="Lowercase letters and hyphens.">
        {({ id, describedBy }) => <Input id={id} aria-describedby={describedBy} />}
      </Field>,
    );
    const input = screen.getByLabelText("Project slug");
    const hint = screen.getByText("Lowercase letters and hyphens.");
    expect(input.getAttribute("aria-describedby")).toBe(hint.id);
    expect(input.getAttribute("aria-invalid")).toBeNull();
  });

  it("announces errors and marks the input invalid", () => {
    render(
      <Field label="Project slug" error="Slug must be lowercase.">
        {({ id, describedBy, invalid }) => (
          <Input id={id} aria-describedby={describedBy} aria-invalid={invalid} />
        )}
      </Field>,
    );
    const input = screen.getByLabelText("Project slug");
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(screen.getByRole("alert").textContent).toBe("Slug must be lowercase.");
  });
});

describe("Table", () => {
  it("exposes an accessible name and column headers", () => {
    render(
      <Table label="Runs">
        <THead>
          <Tr>
            <Th>Run</Th>
            <Th align="right">Pass rate</Th>
          </Tr>
        </THead>
        <TBody>
          <Tr>
            <Td mono>run_01</Td>
            <Td align="right" numeric>
              100%
            </Td>
          </Tr>
        </TBody>
      </Table>,
    );
    const table = screen.getByRole("table", { name: "Runs" });
    expect(table).toBeTruthy();
    expect(screen.getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual([
      "Run",
      "Pass rate",
    ]);
    expect(screen.getByRole("cell", { name: "run_01" })).toBeTruthy();
  });

  it("makes the horizontal scroll wrapper a labeled keyboard focus target", () => {
    render(
      <Table label="Runs">
        <THead>
          <Tr>
            <Th>Run</Th>
          </Tr>
        </THead>
        <TBody>
          <Tr>
            <Td mono>run_01</Td>
          </Tr>
        </TBody>
      </Table>,
    );
    const region = screen.getByRole("region", {
      name: "Runs table, scroll horizontally if needed",
    });
    expect(region.getAttribute("tabindex")).toBe("0");
    expect(within(region).getByRole("table", { name: "Runs" })).toBeTruthy();
  });
});
