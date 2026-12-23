import { requestJson } from "./client";
import type {
  ScenarioDetail,
  ScenarioListResponse,
  ScenarioValidationResponse,
  ScenarioVersionDetail,
  ScenarioVersionListResponse,
} from "./types";
export interface ListScenariosParams {
  limit?: number;
  cursor?: string | null;
  tag?: string;
  order?: "newest" | "oldest";
}

export function listScenarios(
  apiKey: string,
  params: ListScenariosParams = {},
  signal?: AbortSignal,
): Promise<ScenarioListResponse> {
  const search = new URLSearchParams();
  if (params.limit !== undefined) search.set("limit", String(params.limit));
  if (params.cursor) search.set("cursor", params.cursor);
  if (params.tag) search.set("tag", params.tag);
  if (params.order) search.set("order", params.order);
  const query = search.toString();
  return requestJson<ScenarioListResponse>(`/v1/scenarios${query ? `?${query}` : ""}`, {
    apiKey,
    signal,
  });
}

export function getScenario(
  apiKey: string,
  scenarioId: string,
  signal?: AbortSignal,
): Promise<ScenarioDetail> {
  return requestJson<ScenarioDetail>(`/v1/scenarios/${encodeURIComponent(scenarioId)}`, {
    apiKey,
    signal,
  });
}

export function listScenarioVersions(
  apiKey: string,
  scenarioId: string,
  signal?: AbortSignal,
): Promise<ScenarioVersionListResponse> {
  return requestJson<ScenarioVersionListResponse>(
    `/v1/scenarios/${encodeURIComponent(scenarioId)}/versions`,
    { apiKey, signal },
  );
}

export function createScenario(
  apiKey: string,
  yaml: string,
  signal?: AbortSignal,
): Promise<ScenarioDetail> {
  return requestJson<ScenarioDetail>("/v1/scenarios", {
    apiKey,
    method: "POST",
    body: { yaml },
    signal,
  });
}

export function addScenarioVersion(
  apiKey: string,
  scenarioId: string,
  yaml: string,
  signal?: AbortSignal,
): Promise<ScenarioVersionDetail> {
  return requestJson<ScenarioVersionDetail>(
    `/v1/scenarios/${encodeURIComponent(scenarioId)}/versions`,
    { apiKey, method: "POST", body: { yaml }, signal },
  );
}

export function validateScenario(
  apiKey: string,
  yaml: string,
  signal?: AbortSignal,
): Promise<ScenarioValidationResponse> {
  return requestJson<ScenarioValidationResponse>("/v1/scenarios/validate", {
    apiKey,
    method: "POST",
    body: { yaml },
    signal,
  });
}
