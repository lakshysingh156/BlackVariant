import { requestJson } from "./client";
import type { ScenarioTrendsResponse, TrendListResponse } from "./types";

export interface ListTrendsParams {
  limit?: number;
  cursor?: string | null;
}

export interface ScenarioTrendsParams {
  limit?: number;
  cursor?: string | null;
}

function trendQuery(params: ListTrendsParams): string {
  const search = new URLSearchParams();
  if (params.limit !== undefined) search.set("limit", String(params.limit));
  if (params.cursor) search.set("cursor", params.cursor);
  const query = search.toString();
  return query ? `?${query}` : "";
}

export function listTrends(
  apiKey: string,
  params: ListTrendsParams = {},
  signal?: AbortSignal,
): Promise<TrendListResponse> {
  return requestJson<TrendListResponse>(`/v1/trends${trendQuery(params)}`, { apiKey, signal });
}

export function getScenarioTrends(
  apiKey: string,
  scenarioId: string,
  params: ScenarioTrendsParams = {},
  signal?: AbortSignal,
): Promise<ScenarioTrendsResponse> {
  return requestJson<ScenarioTrendsResponse>(
    `/v1/scenarios/${encodeURIComponent(scenarioId)}/trends${trendQuery(params)}`,
    { apiKey, signal },
  );
}
