import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

import {
  CREATED_AT,
  fetchHeader,
  PROJECT_ID,
  fetchUrl,
  jsonResponse,
  makeScenarioDetail,
  makeValidation,
  mockFetch,
  problemResponse,
  renderConsole,
  SCENARIO_ID,
  SCENARIO_YAML,
  sessionWithRole,
} from "../test/console";
import ScenarioEditorPage from "./ScenarioEditorPage";

function newRoutes() {
  return (
    <>
      <Route path="/scenarios/new" element={<ScenarioEditorPage />} />
      <Route path="/scenarios/:scenarioId" element={<h1>Saved scenario placeholder</h1>} />
    </>
  );
}

function editRoutes() {
  return (
    <>
      <Route path="/scenarios" element={<h1>Scenarios placeholder</h1>} />
      <Route path="/scenarios/:scenarioId" element={<ScenarioEditorPage />} />
      <Route path="/scenarios/:scenarioId/trends" element={<h1>Scenario trends placeholder</h1>} />
    </>
  );
}

function requestBody(init?: RequestInit): Record<string, unknown> {
  return JSON.parse(String(init?.body)) as Record<string, unknown>;
}

describe("ScenarioEditorPage", () => {
  it("validates the starter YAML live, creates version 1, and opens the saved scenario", async () => {
    const user = userEvent.setup();
    const fetchMock = mockFetch(async (input, init) => {
      const url = fetchUrl(input);
      const method = init?.method ?? "GET";
      if (url === "/v1/scenarios/validate" && method === "POST") {
        return jsonResponse(makeValidation());
      }
      if (url === "/v1/scenarios" && method === "POST") {
        return jsonResponse(
          makeScenarioDetail({
            latest_version: 1,
            version: {
              version: 1,
              schema_version: 1,
              source_trace_id: null,
              created_at: CREATED_AT,
              scenario_id: SCENARIO_ID,
              yaml: SCENARIO_YAML,
              scenario: { scenario_version: 1, name: "billing refund" },
            },
          }),
          { status: 201 },
        );
      }
      throw new Error(`Unexpected request ${method} ${url}`);
    });

    renderConsole("/scenarios/new", newRoutes());

    expect(screen.getByRole("heading", { name: "New scenario" })).toBeTruthy();
    const textarea = screen.getByLabelText("Scenario YAML") as HTMLTextAreaElement;
    const starterYaml = textarea.value;
    expect(starterYaml).toContain("name: Refund ORD-1001");
    expect(screen.getByText(/131,072 bytes/)).toBeTruthy();
    const editorHint = screen.getByText(
      "Nothing is executed here. Python predicate checks run only in your local replay.",
    );
    expect(textarea.getAttribute("aria-describedby")).toBe(editorHint.id);

    const validationCard = screen.getByRole("region", { name: "Scenario validation" });
    expect(await within(validationCard).findByText("Valid")).toBeTruthy();
    expect(within(validationCard).getByText("billing refund")).toBeTruthy();
    expect(within(validationCard).getByText("get_order")).toBeTruthy();
    expect(within(validationCard).getByText("refund_order")).toBeTruthy();

    const validateCall = fetchMock.mock.calls.find(
      ([input, init]) =>
        fetchUrl(input as RequestInfo | URL) === "/v1/scenarios/validate" &&
        init?.method === "POST",
    );
    expect(validateCall).toBeDefined();
    expect(requestBody(validateCall?.[1])).toEqual({ yaml: starterYaml });
    expect(fetchHeader(validateCall?.[1], "X-BV-Project-ID")).toBe(PROJECT_ID);
    expect(fetchHeader(validateCall?.[1], "Authorization")).toBeNull();
    expect((validateCall?.[1]?.headers as Record<string, string>)["Content-Type"]).toBe(
      "application/json",
    );

    const saveButton = screen.getByRole("button", { name: "Save scenario" }) as HTMLButtonElement;
    await waitFor(() => expect(saveButton.disabled).toBe(false));
    await user.click(saveButton);

    expect(await screen.findByRole("heading", { name: "Saved scenario placeholder" })).toBeTruthy();
    const createCall = fetchMock.mock.calls.find(
      ([input, init]) =>
        fetchUrl(input as RequestInfo | URL) === "/v1/scenarios" && init?.method === "POST",
    );
    expect(createCall).toBeDefined();
    expect(requestBody(createCall?.[1])).toEqual({ yaml: starterYaml });
  });

  it("copies the YAML to the clipboard and indents with Tab and Shift+Tab", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });
    mockFetch(async (input, init) => {
      if (fetchUrl(input) === "/v1/scenarios/validate" && init?.method === "POST") {
        return jsonResponse(makeValidation());
      }
      throw new Error("Unexpected request");
    });

    renderConsole("/scenarios/new", newRoutes());

    const textarea = screen.getByLabelText("Scenario YAML") as HTMLTextAreaElement;
    const starterYaml = textarea.value;
    const anchor = starterYaml.indexOf("name:");

    fireEvent.click(screen.getByRole("button", { name: "Copy YAML" }));

    expect(writeText).toHaveBeenCalledTimes(1);
    expect(writeText).toHaveBeenCalledWith(starterYaml);
    const copiedNotice = await screen.findByText("Copied scenario YAML to the clipboard.");
    expect(copiedNotice).toBeTruthy();

    textarea.setSelectionRange(anchor, anchor);
    fireEvent.keyDown(textarea, { key: "Tab" });

    expect(textarea.value).toBe(
      `${starterYaml.slice(0, anchor)}  ${starterYaml.slice(anchor)}`,
    );
    expect(screen.getByText("Unsaved changes")).toBeTruthy();

    textarea.setSelectionRange(anchor + 2, anchor + 2);
    fireEvent.keyDown(textarea, { key: "Tab", shiftKey: true });

    expect(textarea.value).toBe(starterYaml);
    expect(screen.queryByText("Unsaved changes")).toBeNull();
  });

  it("shows validation errors and keeps save disabled for invalid YAML", async () => {
    mockFetch(async (input, init) => {
      if (fetchUrl(input) === "/v1/scenarios/validate" && init?.method === "POST") {
        return jsonResponse(
          makeValidation({
            valid: false,
            kind: "validation",
            message: "Scenario failed validation.",
            errors: [
              { location: "checks.0.name", message: "Unknown check name.", type: "value_error" },
            ],
            summary: null,
          }),
        );
      }
      throw new Error("Unexpected request");
    });

    renderConsole("/scenarios/new", newRoutes());

    const validationCard = screen.getByRole("region", { name: "Scenario validation" });
    expect(await within(validationCard).findByText("Invalid")).toBeTruthy();
    expect(within(validationCard).getByText("Scenario failed validation.")).toBeTruthy();
    expect(within(validationCard).getByText("checks.0.name")).toBeTruthy();
    expect(within(validationCard).getByText("Unknown check name.")).toBeTruthy();
    expect(within(validationCard).getByText("Schema validation failed")).toBeTruthy();
    expect(
      (screen.getByRole("button", { name: "Save scenario" }) as HTMLButtonElement).disabled,
    ).toBe(true);
    expect(screen.getByLabelText("Scenario YAML").getAttribute("aria-invalid")).toBe("true");
  });

  it("loads a saved scenario, lists immutable versions, and appends a new version with Ctrl+S", async () => {
    const scenario = makeScenarioDetail();
    const newYaml = `${SCENARIO_YAML}# changed by reviewer\n`;
    const fetchMock = mockFetch(async (input, init) => {
      const url = fetchUrl(input);
      const method = init?.method ?? "GET";
      if (url === `/v1/scenarios/${SCENARIO_ID}` && method === "GET") {
        return jsonResponse(scenario);
      }
      if (url === `/v1/scenarios/${SCENARIO_ID}/versions` && method === "GET") {
        return jsonResponse({
          items: [
            {
              version: 2,
              schema_version: 1,
              source_trace_id: null,
              created_at: "2026-12-22T10:00:00Z",
            },
            {
              version: 1,
              schema_version: 1,
              source_trace_id: "0190f3a0-0000-7000-8000-000000000999",
              created_at: "2026-12-20T08:15:00Z",
            },
          ],
        });
      }
      if (url === "/v1/scenarios/validate" && method === "POST") {
        return jsonResponse(makeValidation());
      }
      if (url === `/v1/scenarios/${SCENARIO_ID}/versions` && method === "POST") {
        return jsonResponse(
          {
            version: 3,
            schema_version: 1,
            source_trace_id: null,
            created_at: CREATED_AT,
            scenario_id: SCENARIO_ID,
            yaml: newYaml,
            scenario: { scenario_version: 1, name: "billing refund" },
          },
          { status: 201 },
        );
      }
      throw new Error(`Unexpected request ${method} ${url}`);
    });

    renderConsole(`/scenarios/${SCENARIO_ID}`, editRoutes());

    expect(screen.getByText("Loading scenario")).toBeTruthy();
    expect(await screen.findByRole("heading", { name: "billing refund" })).toBeTruthy();
    const titleRow = screen.getByRole("heading", { name: "billing refund" }).parentElement;
    expect(titleRow).not.toBeNull();
    expect(within(titleRow as HTMLElement).getByText("v2")).toBeTruthy();
    expect(screen.getByRole("link", { name: "View trends" }).getAttribute("href")).toBe(
      `/scenarios/${SCENARIO_ID}/trends`,
    );

    const textarea = screen.getByLabelText("Scenario YAML") as HTMLTextAreaElement;
    expect(textarea.value).toBe(SCENARIO_YAML);

    const validationCard = screen.getByRole("region", { name: "Scenario validation" });
    expect(await within(validationCard).findByText("Valid")).toBeTruthy();
    const saveButton = screen.getByRole("button", {
      name: "Save new version",
    }) as HTMLButtonElement;
    expect(saveButton.disabled).toBe(true);

    const versionCard = screen.getByRole("region", { name: "Version history" });
    expect(within(versionCard).getByText("2 versions")).toBeTruthy();
    const items = within(versionCard).getAllByRole("listitem");
    expect(items[0]?.textContent).toContain("v2");
    expect(items[0]?.textContent).toContain("Latest");
    expect(items[1]?.textContent).toContain("v1");
    expect(items[1]?.textContent).toContain("from trace 0190f3a0");

    fireEvent.change(textarea, { target: { value: newYaml } });
    expect(screen.getByText("Unsaved changes")).toBeTruthy();
    expect(saveButton.disabled).toBe(true);

    await waitFor(
      () => {
        const validationCall = fetchMock.mock.calls
          .filter(
            ([input, init]) =>
              fetchUrl(input as RequestInfo | URL) === "/v1/scenarios/validate" &&
              init?.method === "POST",
          )
          .at(-1);
        expect(requestBody(validationCall?.[1])).toEqual({ yaml: newYaml });
      },
      { timeout: 2000 },
    );
    await waitFor(() => expect(saveButton.disabled).toBe(false));

    fireEvent.keyDown(window, { key: "s", ctrlKey: true });

    expect(
      await screen.findByText("Saved as version 3. Earlier versions stay immutable."),
    ).toBeTruthy();
    const postVersionCall = fetchMock.mock.calls.find(
      ([input, init]) =>
        fetchUrl(input as RequestInfo | URL) === `/v1/scenarios/${SCENARIO_ID}/versions` &&
        init?.method === "POST",
    );
    expect(postVersionCall).toBeDefined();
    expect(requestBody(postVersionCall?.[1])).toEqual({ yaml: newYaml });
    expect(fetchHeader(postVersionCall?.[1], "X-BV-Project-ID")).toBe(PROJECT_ID);
    expect(fetchHeader(postVersionCall?.[1], "Authorization")).toBeNull();
    expect(screen.queryByText("Unsaved changes")).toBeNull();
    const updatedTitleRow = screen.getByRole("heading", { name: "billing refund" }).parentElement;
    expect(within(updatedTitleRow as HTMLElement).getByText("v3")).toBeTruthy();
    expect(
      screen.getByText("Immutable versions. Saving appends v4 without changing earlier versions."),
    ).toBeTruthy();
    expect(within(versionCard).getByText("3 versions")).toBeTruthy();
    const updatedItems = within(versionCard).getAllByRole("listitem");
    expect(updatedItems).toHaveLength(3);
    expect(updatedItems[0]?.textContent).toContain("v3");
    expect(updatedItems[0]?.textContent).toContain("Latest");
  });

  it("enforces the YAML limit in UTF-8 bytes rather than characters", async () => {
    const fetchMock = mockFetch(async (input, init) => {
      if (fetchUrl(input) === "/v1/scenarios/validate" && init?.method === "POST") {
        return jsonResponse(makeValidation());
      }
      throw new Error("Unexpected request");
    });

    renderConsole("/scenarios/new", newRoutes());
    const textarea = screen.getByLabelText("Scenario YAML") as HTMLTextAreaElement;
    const starterYaml = textarea.value;
    const validationCard = screen.getByRole("region", { name: "Scenario validation" });
    expect(await within(validationCard).findByText("Valid")).toBeTruthy();

    const oversizedYaml = `name: ${"é".repeat(70_000)}`;
    fireEvent.change(textarea, { target: { value: oversizedYaml } });

    expect(oversizedYaml.length).toBeLessThan(131_072);
    expect(new TextEncoder().encode(oversizedYaml).length).toBe(140_006);
    expect(screen.getByText("140,006 / 131,072 bytes")).toBeTruthy();
    expect(within(validationCard).getByText("Too large")).toBeTruthy();
    expect(
      within(validationCard).getByText("YAML is 140,006 bytes; the limit is 131,072 bytes."),
    ).toBeTruthy();
    expect(
      (screen.getByRole("button", { name: "Save scenario" }) as HTMLButtonElement).disabled,
    ).toBe(true);

    await new Promise((resolve) => window.setTimeout(resolve, 450));
    const validationCalls = fetchMock.mock.calls.filter(
      ([input, init]) =>
        fetchUrl(input as RequestInfo | URL) === "/v1/scenarios/validate" &&
        init?.method === "POST",
    );
    expect(validationCalls.length).toBe(1);
    expect(requestBody(validationCalls[0]?.[1])).toEqual({ yaml: starterYaml });
  });

  it("asks before leaving with unsaved edits and can stay or discard", async () => {
    const user = userEvent.setup();
    const scenario = makeScenarioDetail();
    mockFetch(async (input, init) => {
      const url = fetchUrl(input);
      const method = init?.method ?? "GET";
      if (url === `/v1/scenarios/${SCENARIO_ID}` && method === "GET") {
        return jsonResponse(scenario);
      }
      if (url === `/v1/scenarios/${SCENARIO_ID}/versions` && method === "GET") {
        return jsonResponse({
          items: [
            {
              version: 2,
              schema_version: 1,
              source_trace_id: null,
              created_at: "2026-12-22T10:00:00Z",
            },
            {
              version: 1,
              schema_version: 1,
              source_trace_id: null,
              created_at: "2026-12-20T08:15:00Z",
            },
          ],
        });
      }
      if (url === "/v1/scenarios/validate" && method === "POST") {
        return jsonResponse(makeValidation());
      }
      throw new Error(`Unexpected request ${method} ${url}`);
    });

    const { router } = renderConsole(`/scenarios/${SCENARIO_ID}`, editRoutes());
    expect(await screen.findByRole("heading", { name: "billing refund" })).toBeTruthy();
    const textarea = screen.getByLabelText("Scenario YAML") as HTMLTextAreaElement;
    const dirtyYaml = `${SCENARIO_YAML}# unsaved edit\n`;
    fireEvent.change(textarea, { target: { value: dirtyYaml } });
    expect(screen.getByText("Unsaved changes")).toBeTruthy();

    await user.click(screen.getByRole("link", { name: "View trends" }));
    expect(await screen.findByRole("dialog", { name: "Discard unsaved changes?" })).toBeTruthy();
    expect(router.state.location.pathname).toBe(`/scenarios/${SCENARIO_ID}`);
    expect(textarea.value).toBe(dirtyYaml);

    await user.click(screen.getByRole("button", { name: "Stay on page" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(router.state.location.pathname).toBe(`/scenarios/${SCENARIO_ID}`);
    expect(screen.getByText("Unsaved changes")).toBeTruthy();

    await user.click(screen.getByRole("link", { name: "View trends" }));
    await user.click(await screen.findByRole("button", { name: "Discard changes" }));

    expect(
      await screen.findByRole("heading", { name: "Scenario trends placeholder" }),
    ).toBeTruthy();
    expect(router.state.location.pathname).toBe(`/scenarios/${SCENARIO_ID}/trends`);
  });

  it("shows a not-found state with a way back to scenarios", async () => {
    const user = userEvent.setup();
    mockFetch(async () =>
      problemResponse(404, "Scenario Not Found", {
        detail: "No scenario with that id exists in this project.",
      }),
    );

    renderConsole("/scenarios/missing-scenario", editRoutes());

    expect(await screen.findByRole("heading", { name: "Scenario not found" })).toBeTruthy();
    expect(
      screen.getByText(
        "This scenario does not exist in the connected project, or the id is wrong.",
      ),
    ).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Back to scenarios" }));
    expect(await screen.findByRole("heading", { name: "Scenarios placeholder" })).toBeTruthy();
  });

  it("renders a read-only editor for viewers without fetching validation", () => {
    const fetchMock = mockFetch(async () => {
      throw new Error("Viewer editor should not call the API");
    });

    renderConsole("/scenarios/new", newRoutes(), { session: sessionWithRole("viewer") });

    expect(screen.getByRole("heading", { name: "New scenario" })).toBeTruthy();
    expect(
      screen.getByText(/You have viewer access to this project\. Editing, validating and saving/),
    ).toBeTruthy();
    expect(screen.getByText("Read-only")).toBeTruthy();
    const textarea = screen.getByLabelText("Scenario YAML") as HTMLTextAreaElement;
    expect(textarea.readOnly).toBe(true);
    const save = screen.getByRole("button", { name: "Save scenario" }) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    expect(save.title).toBe("Viewer access is read-only");
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
