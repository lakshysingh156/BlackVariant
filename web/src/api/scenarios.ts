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
    signal,
  });
}

export function getScenario(scenarioId: string, signal?: AbortSignal): Promise<ScenarioDetail> {
  return requestJson<ScenarioDetail>(`/v1/scenarios/${encodeURIComponent(scenarioId)}`, {
    signal,
  });
}

export function listScenarioVersions(
  scenarioId: string,
  signal?: AbortSignal,
): Promise<ScenarioVersionListResponse> {
  return requestJson<ScenarioVersionListResponse>(
    `/v1/scenarios/${encodeURIComponent(scenarioId)}/versions`,
    { signal },
  );
}

export function createScenario(yaml: string, signal?: AbortSignal): Promise<ScenarioDetail> {
  return requestJson<ScenarioDetail>("/v1/scenarios", {
    method: "POST",
    body: { yaml },
    signal,
  });
}

export function addScenarioVersion(
  scenarioId: string,
  yaml: string,
  signal?: AbortSignal,
): Promise<ScenarioVersionDetail> {
  return requestJson<ScenarioVersionDetail>(
    `/v1/scenarios/${encodeURIComponent(scenarioId)}/versions`,
    { method: "POST", body: { yaml }, signal },
  );
}

export function validateScenario(
  yaml: string,
  signal?: AbortSignal,
): Promise<ScenarioValidationResponse> {
  return requestJson<ScenarioValidationResponse>("/v1/scenarios/validate", {
    method: "POST",
    body: { yaml },
    signal,
  });
}
