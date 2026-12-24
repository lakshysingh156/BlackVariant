import { requestJson, requestText } from "./client";
import type { RunDetail, RunListResponse, RunScenarioComparison, Verdict } from "./types";

export interface ListRunsParams {
  limit?: number;
  cursor?: string | null;
  verdict?: Verdict;
  order?: "newest" | "oldest";
}

export function listRuns(
  apiKey: string,
  params: ListRunsParams = {},
  signal?: AbortSignal,
): Promise<RunListResponse> {
  const search = new URLSearchParams();
  if (params.limit !== undefined) search.set("limit", String(params.limit));
  if (params.cursor) search.set("cursor", params.cursor);
  if (params.verdict) search.set("verdict", params.verdict);
  if (params.order) search.set("order", params.order);
  const query = search.toString();
  return requestJson<RunListResponse>(`/v1/runs${query ? `?${query}` : ""}`, { apiKey, signal });
}

export function getRun(apiKey: string, runId: string, signal?: AbortSignal): Promise<RunDetail> {
  return requestJson<RunDetail>(`/v1/runs/${encodeURIComponent(runId)}`, { apiKey, signal });
}

export function getRunScenarioComparison(
  apiKey: string,
  runId: string,
  scenarioId: string,
  signal?: AbortSignal,
): Promise<RunScenarioComparison> {
  return requestJson<RunScenarioComparison>(
    `/v1/runs/${encodeURIComponent(runId)}/scenarios/${encodeURIComponent(scenarioId)}`,
    { apiKey, signal },
  );
}

export function exportRunCsv(apiKey: string, runId: string, signal?: AbortSignal): Promise<string> {
  return requestText(`/v1/runs/${encodeURIComponent(runId)}/export.csv`, { apiKey, signal });
}
