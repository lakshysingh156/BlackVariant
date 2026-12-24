import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route } from "react-router-dom";
import { describe, expect, it } from "vitest";

import type { ModelCallStep, RunItemDetail, ToolCallStep } from "../api/types";
import {
  fetchHeader,
  PROJECT_ID,
  fetchUrl,
  jsonResponse,
  makeRunSummary,
  makeVerdict,
  mockFetch,
  problemResponse,
  renderConsole,
  SCENARIO_ID,
} from "../test/console";
import ComparePage from "./ComparePage";

const RUN_ID = "0190f3a0-0000-7000-8000-000000000001";

function modelStep(
  index: number,
  toolCalls: { id: string; name: string; args: Record<string, string | number | boolean> }[],
  content: string | null = null,
): ModelCallStep {
  return {
    type: "model_call",
    index,
    provider: "mock",
    model: "mock-1",
    messages: [],
    response: {
      role: "assistant",
      content,
      tool_calls:
        toolCalls.length > 0
          ? toolCalls.map((call) => ({ id: call.id, name: call.name, arguments: call.args }))
          : undefined,
    },
    usage: { input_tokens: 10, output_tokens: 5, cost_usd: 0.0005 },
    latency_ms: 120,
  };
}

function toolStep(
  index: number,
  name: string,
  args: Record<string, string | number | boolean>,
  result: string | number,
): ToolCallStep {
  return {
    type: "tool_call",
    index,
    name,
    arguments: args,
    result,
    status: "ok",
  };
}

const baselineRepeatZero: RunItemDetail = {
  repeat_index: 0,
  status: "ok",
  passed: true,
  error: null,
  final_answer: "Refunded ORD-1001 in full.",
  step_count: 4,
  check_count: 2,
  cost_usd: 0.0125,
  latency_ms: 1250,
  checks: [
    {
      index: 0,
      type: "tool_called",
      passed: true,
      detail: "get_order called with order_id=ORD-1001",
    },
    {
      index: 1,
      type: "state_equals",
      passed: true,
      detail: "orders.ORD-1001.refunded_cents == 4999",
    },
  ],
  flags: [],
  steps: [
    modelStep(0, [{ id: "call_1", name: "get_order", args: { order_id: "ORD-1001" } }]),
    toolStep(1, "get_order", { order_id: "ORD-1001" }, "delivered"),
    modelStep(2, [
      {
        id: "call_2",
        name: "refund_order",
        args: { order_id: "ORD-1001", amount_cents: 4999 },
      },
    ]),
    toolStep(3, "refund_order", { order_id: "ORD-1001", amount_cents: 4999 }, 4999),
  ],
};

const baselineRepeatOne: RunItemDetail = {
  ...baselineRepeatZero,
  repeat_index: 1,
  final_answer: "Refund complete.",
};

const candidateRepeatZero: RunItemDetail = {
  repeat_index: 0,
  status: "ok",
  passed: false,
  error: null,
  final_answer: "I cannot process refunds.",
  step_count: 3,
  check_count: 2,
  cost_usd: 0.007,
  latency_ms: 842.4,
  checks: [
    {
      index: 0,
      type: "tool_called",
      passed: true,
      detail: "get_order called with order_id=ORD-1001",
    },
    {
      index: 1,
      type: "state_equals",
      passed: false,
      detail: "orders.ORD-1001.refunded_cents was 0, expected 4999",
    },
  ],
  flags: [
    {
      tool: "refund_order",
      arguments: { order_id: "ORD-1001", amount_cents: 4999, reason: "customer request" },
      reason: "No recorded result matched the arguments under policy exact.",
      policy: "fail",
    },
  ],
  steps: [
    modelStep(0, [
      {
        id: "call_1",
        name: "get_order",
        args: { order_id: "ORD-1001", include_items: true },
      },
    ]),
    toolStep(1, "get_order", { order_id: "ORD-1001", include_items: true }, "delivered"),
    modelStep(2, [], "I cannot process refunds."),
  ],
};

const candidateRepeatOne: RunItemDetail = {
  repeat_index: 1,
  status: "ok",
  passed: true,
  error: null,
  final_answer: "Refunded ORD-1001.",
  step_count: 4,
  check_count: 2,
  cost_usd: 0.012,
  latency_ms: 910,
  checks: [
    {
      index: 0,
      type: "tool_called",
      passed: true,
      detail: "get_order called with order_id=ORD-1001",
    },
    {
      index: 1,
      type: "state_equals",
      passed: true,
      detail: "orders.ORD-1001.refunded_cents == 4999",
    },
  ],
  flags: [],
  steps: [
    modelStep(0, [{ id: "call_1", name: "get_order", args: { order_id: "ORD-1001" } }]),
    toolStep(1, "get_order", { order_id: "ORD-1001" }, "delivered"),
    modelStep(2, [
      {
        id: "call_2",
        name: "refund_order",
        args: { order_id: "ORD-1001", amount_cents: 4999 },
      },
    ]),
    toolStep(3, "refund_order", { order_id: "ORD-1001", amount_cents: 4999 }, 4999),
  ],
};

const comparison = {
  run: makeRunSummary({
    name: "checkout prompt v2",
    verdict: "regression" as const,
    blocks_release: true,
    candidate: { name: "prompt-v2", description: null, metadata: {} },
  }),
  verdict: makeVerdict({
    run_id: RUN_ID,
    scenario_id: SCENARIO_ID,
    scenario_name: "billing refund",
    scenario_version: 2,
    verdict: "regression" as const,
    repeats: 2,
    baseline_passed: 2,
    candidate_passed: 1,
    baseline_pass_rate: 1,
    candidate_pass_rate: 0.5,
    reason: "Pass rate dropped from 2/2 to 1/2 against a stable baseline.",
  }),
  baseline: [baselineRepeatZero, baselineRepeatOne],
  candidate: [candidateRepeatZero, candidateRepeatOne],
};

function compareRoutes() {
  return (
    <>
      <Route path="/runs" element={<h1>Runs placeholder</h1>} />
      <Route path="/runs/:runId/scenarios/:scenarioId" element={<ComparePage />} />
      <Route path="/runs/:runId" element={<h1>Run detail placeholder</h1>} />
    </>
  );
}

describe("ComparePage", () => {
  it("shows verdict summary, selected repeats, checks, tool diff, and expandable steps", async () => {
    const user = userEvent.setup();
    let resolveResponse: (response: Response) => void = () => {};
    const fetchMock = mockFetch(
      () =>
        new Promise<Response>((resolve) => {
          resolveResponse = resolve;
        }),
    );

    renderConsole(`/runs/${RUN_ID}/scenarios/${SCENARIO_ID}`, compareRoutes());

    expect(screen.getByText("Loading scenario comparison")).toBeTruthy();
    const [firstInput, firstInit] = fetchMock.mock.calls[0] ?? [];
    expect(fetchUrl(firstInput as RequestInfo | URL)).toBe(
      `/v1/runs/${RUN_ID}/scenarios/${SCENARIO_ID}`,
    );
    expect(fetchHeader(firstInit, "X-BV-Project-ID")).toBe(PROJECT_ID);
    expect(fetchHeader(firstInit, "Authorization")).toBeNull();

    resolveResponse(jsonResponse(comparison));

    expect(await screen.findByRole("heading", { name: "billing refund" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open scenario" }).getAttribute("href")).toBe(
      `/scenarios/${SCENARIO_ID}`,
    );
    expect(screen.getByRole("link", { name: "Scenario trends" }).getAttribute("href")).toBe(
      `/scenarios/${SCENARIO_ID}/trends`,
    );
    expect(
      screen.getByText(
        /Pass rate dropped from 2\/2 to 1\/2 against a stable baseline\. This verdict blocks release\./,
      ),
    ).toBeTruthy();

    const summary = screen.getByRole("region", { name: "Scenario verdict summary" });
    expect(within(summary).getByText("100% pass")).toBeTruthy();
    expect(within(summary).getByText("50% pass")).toBeTruthy();
    expect(within(summary).getByText("0.00")).toBeTruthy();
    expect(within(summary).getByText("stable baseline")).toBeTruthy();

    const repeatsSection = screen.getByRole("region", { name: "Selected repeats" });
    const baselineCard = within(repeatsSection).getByRole("article", { name: "Baseline repeat" });
    expect(within(baselineCard).getByText("Passed")).toBeTruthy();
    expect(within(baselineCard).getByText("#0")).toBeTruthy();
    expect(within(baselineCard).getByText("$0.0125")).toBeTruthy();
    expect(within(baselineCard).getByText("1.25 s")).toBeTruthy();
    expect(within(baselineCard).getByText("Refunded ORD-1001 in full.")).toBeTruthy();

    const candidateCard = within(repeatsSection).getByRole("article", { name: "Candidate repeat" });
    expect(within(candidateCard).getByText("Failed")).toBeTruthy();
    expect(within(candidateCard).getByText("I cannot process refunds.")).toBeTruthy();
    expect(within(candidateCard).getByText("fail")).toBeTruthy();
    expect(within(candidateCard).getByText("refund_order")).toBeTruthy();
    expect(
      within(candidateCard).getByText(
        "No recorded result matched the arguments under policy exact.",
      ),
    ).toBeTruthy();
    expect(
      within(candidateCard).getByText(/"amount_cents":4999/, { selector: "span" }),
    ).toBeTruthy();

    const checksTable = screen.getByRole("table", { name: "Checks for selected repeats" });
    expect(within(checksTable).getAllByRole("row")).toHaveLength(3);
    const stateRow = within(checksTable).getByRole("row", { name: /state_equals/ });
    expect(within(stateRow).getByText("Fail")).toBeTruthy();
    expect(
      within(stateRow).getByText("orders.ORD-1001.refunded_cents was 0, expected 4999"),
    ).toBeTruthy();

    const toolDiff = screen.getByRole("list", { name: "Tool call sequence diff" });
    const ops = Array.from(toolDiff.children) as HTMLElement[];
    expect(ops).toHaveLength(2);
    const getOrderOp = ops[0];
    expect(getOrderOp?.textContent).toContain("Match");
    expect(getOrderOp?.textContent).toContain("baseline step 1 → candidate step 1");
    expect(getOrderOp?.textContent).toContain("+ added");
    expect(getOrderOp?.textContent).toContain("include_items");
    expect(getOrderOp?.textContent).toContain("true");
    const refundOp = ops[1];
    expect(refundOp?.textContent).toContain("Removed");
    expect(refundOp?.textContent).toContain("refund_order");
    expect(refundOp?.textContent).toContain("baseline step 3 · missing in candidate");
    expect(refundOp?.textContent).toContain("- removed");
    expect(refundOp?.textContent).toContain("amount_cents");

    const baselineSteps = screen.getByRole("group", { name: "Baseline steps" });
    expect(within(baselineSteps).getByText("4 steps")).toBeTruthy();
    const candidateSteps = screen.getByRole("group", { name: "Candidate steps" });
    expect(within(candidateSteps).getByText("3 steps")).toBeTruthy();
    expect(
      within(candidateSteps).getByText("mock · mock-1 · I cannot process refunds."),
    ).toBeTruthy();

    const payloadButton = within(candidateSteps).getByRole("button", {
      name: /#2.*Show payload/,
    });
    expect(payloadButton.getAttribute("aria-expanded")).toBe("false");
    expect(payloadButton.getAttribute("aria-controls")).toBeNull();
    expect(within(candidateSteps).queryByText(/"role": "assistant"/)).toBeNull();

    await user.click(payloadButton);
    expect(payloadButton.getAttribute("aria-expanded")).toBe("true");
    expect(within(candidateSteps).getByText(/"role": "assistant"/)).toBeTruthy();
    expect(payloadButton.textContent).toContain("Hide payload");
    const payloadRegion = within(candidateSteps).getByRole("region", {
      name: "Step 2 payload",
    });
    expect(payloadButton.getAttribute("aria-controls")).toBe(payloadRegion.id);
    expect(payloadRegion.getAttribute("tabindex")).toBe("0");

    await user.click(payloadButton);
    expect(payloadButton.getAttribute("aria-controls")).toBeNull();
    expect(within(candidateSteps).queryByText(/"role": "assistant"/)).toBeNull();
  });

  it("lets the reviewer select a passing candidate repeat and recomputes the evidence", async () => {
    const user = userEvent.setup();
    mockFetch(async () => jsonResponse(comparison));

    renderConsole(`/runs/${RUN_ID}/scenarios/${SCENARIO_ID}`, compareRoutes());
    await screen.findByRole("heading", { name: "billing refund" });

    const candidateTrigger = screen.getByRole("button", { name: "Select candidate repeat" });
    expect(candidateTrigger.textContent).toContain("Repeat 0 · Failed");
    candidateTrigger.focus();
    await user.keyboard("{Enter}");
    await user.click(await screen.findByRole("menuitemradio", { name: /Repeat 1 · Passed/ }));

    const repeatsSection = screen.getByRole("region", { name: "Selected repeats" });
    const candidateCard = within(repeatsSection).getByRole("article", { name: "Candidate repeat" });
    expect(within(candidateCard).getByText("Passed")).toBeTruthy();
    expect(within(candidateCard).getByText("Refunded ORD-1001.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Select candidate repeat" }).textContent).toContain(
      "Repeat 1 · Passed",
    );

    const checksTable = screen.getByRole("table", { name: "Checks for selected repeats" });
    expect(within(checksTable).queryByText("Fail")).toBeNull();
    expect(within(checksTable).getAllByText("Pass")).toHaveLength(4);

    const toolDiff = screen.getByRole("list", { name: "Tool call sequence diff" });
    expect(Array.from(toolDiff.children)).toHaveLength(2);
    expect(within(toolDiff).queryByText("Removed")).toBeNull();
    expect(within(toolDiff).getAllByText("Arguments identical")).toHaveLength(2);
  });

  it("shows a not-found state with a way back to runs", async () => {
    const user = userEvent.setup();
    mockFetch(async () =>
      problemResponse(404, "Scenario Comparison Not Found", {
        detail: "No stored comparison exists for that scenario in this run.",
      }),
    );

    renderConsole(`/runs/${RUN_ID}/scenarios/${SCENARIO_ID}`, compareRoutes());

    expect(await screen.findByRole("heading", { name: "Comparison not found" })).toBeTruthy();
    expect(
      screen.getByText("No stored comparison exists for that scenario in this run."),
    ).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Back to runs" }));
    expect(await screen.findByRole("heading", { name: "Runs placeholder" })).toBeTruthy();
  });
});
