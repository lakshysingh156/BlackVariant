import { requestJson, requestNoContent } from "./client";
import type {
  AuditListResponse,
  ProjectMember,
  ProjectMemberListResponse,
  ProjectSettings,
  ProjectSettingsUpdate,
  ProviderName,
  ProviderSecret,
  ProviderSecretListResponse,
  RetentionPurgeReport,
  Role,
} from "./types";

export interface ListAuditParams {
  limit?: number;
  cursor?: string | null;
  action?: string;
}

export function getProjectSettings(signal?: AbortSignal): Promise<ProjectSettings> {
  return requestJson<ProjectSettings>("/v1/project/settings", { signal });
}

export function updateProjectSettings(
  payload: ProjectSettingsUpdate,
  signal?: AbortSignal,
): Promise<ProjectSettings> {
  return requestJson<ProjectSettings>("/v1/project/settings", {
    method: "PATCH",
    body: payload,
    signal,
  });
}

export function purgeProjectRetention(signal?: AbortSignal): Promise<RetentionPurgeReport> {
  return requestJson<RetentionPurgeReport>("/v1/project/retention/purge", {
    method: "POST",
    signal,
  });
}

export function listMembers(signal?: AbortSignal): Promise<ProjectMemberListResponse> {
  return requestJson<ProjectMemberListResponse>("/v1/project/members", { signal });
}

export function addMember(email: string, role: Role, signal?: AbortSignal): Promise<ProjectMember> {
  return requestJson<ProjectMember>("/v1/project/members", {
    method: "POST",
    body: { email, role },
    signal,
  });
}

export function updateMemberRole(
  userId: string,
  role: Role,
  signal?: AbortSignal,
): Promise<ProjectMember> {
  return requestJson<ProjectMember>(`/v1/project/members/${encodeURIComponent(userId)}`, {
    method: "PATCH",
    body: { role },
    signal,
  });
}

export function removeMember(userId: string, signal?: AbortSignal): Promise<void> {
  return requestNoContent(`/v1/project/members/${encodeURIComponent(userId)}`, {
    method: "DELETE",
    signal,
  });
}

export function listProviderSecrets(signal?: AbortSignal): Promise<ProviderSecretListResponse> {
  return requestJson<ProviderSecretListResponse>("/v1/project/provider-secrets", { signal });
}

export function putProviderSecret(
  provider: ProviderName,
  label: string,
  secret: string,
  signal?: AbortSignal,
): Promise<ProviderSecret> {
  return requestJson<ProviderSecret>(
    `/v1/project/provider-secrets/${encodeURIComponent(provider)}`,
    { method: "PUT", body: { label, secret }, signal },
  );
}

export function deleteProviderSecret(provider: ProviderName, signal?: AbortSignal): Promise<void> {
  return requestNoContent(`/v1/project/provider-secrets/${encodeURIComponent(provider)}`, {
    method: "DELETE",
    signal,
  });
}

export function listAuditEvents(
  params: ListAuditParams = {},
  signal?: AbortSignal,
): Promise<AuditListResponse> {
  const search = new URLSearchParams();
  if (params.limit !== undefined) search.set("limit", String(params.limit));
  if (params.cursor) search.set("cursor", params.cursor);
  if (params.action) search.set("action", params.action);
  const query = search.toString();
  return requestJson<AuditListResponse>(`/v1/project/audit${query ? `?${query}` : ""}`, {
    signal,
  });
}
