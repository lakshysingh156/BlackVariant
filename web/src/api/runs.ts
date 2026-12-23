import { requestJson } from "./client";
import type { RunDetail, RunListResponse, Verdict } from "./types";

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
