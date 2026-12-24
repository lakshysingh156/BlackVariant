import { requestJson } from "./client";
import type { AuthMeResponse, LogoutResponse, OAuthProvidersResponse } from "./types";

export function fetchOAuthProviders(signal?: AbortSignal): Promise<OAuthProvidersResponse> {
  return requestJson<OAuthProvidersResponse>("/v1/auth/providers", {
    authenticated: false,
    projectId: null,
    signal,
  });
}

export function signInWithPassword(
  email: string,
  password: string,
  signal?: AbortSignal,
): Promise<AuthMeResponse> {
  return requestJson<AuthMeResponse>("/v1/auth/login", {
    method: "POST",
    body: { email, password },
    authenticated: false,
    projectId: null,
    signal,
  });
}

export function fetchSession(
  projectId?: string | null,
  signal?: AbortSignal,
): Promise<AuthMeResponse> {
  return requestJson<AuthMeResponse>("/v1/auth/me", {
    authenticated: false,
    projectId: projectId ?? null,
    signal,
  });
}

export function endSession(signal?: AbortSignal): Promise<LogoutResponse> {
  return requestJson<LogoutResponse>("/v1/auth/logout", { method: "POST", signal });
}
