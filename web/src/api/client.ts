import type { ProblemFieldError } from "./types";

const API_BASE = (import.meta.env.VITE_BV_API_URL ?? "").replace(/\/+$/, "");

export interface ApiErrorInit {
  status: number;
  title: string;
  detail: string;
  type: string;
  errors: readonly ProblemFieldError[];
  requestId: string | null;
}

export class ApiError extends Error {
  readonly status: number;
  readonly title: string;
  readonly detail: string;
  readonly type: string;
  readonly errors: readonly ProblemFieldError[];
  readonly requestId: string | null;

  constructor(init: ApiErrorInit) {
    super(init.detail || init.title);
    this.name = "ApiError";
    this.status = init.status;
    this.title = init.title;
    this.detail = init.detail;
    this.type = init.type;
    this.errors = init.errors;
    this.requestId = init.requestId;
  }
}

export interface ApiSession {
  csrfToken: string | null;
  projectId: string | null;
  onUnauthorized: (() => void) | null;
}

const EMPTY_SESSION: ApiSession = {
  csrfToken: null,
  projectId: null,
  onUnauthorized: null,
};

let apiSession: ApiSession = { ...EMPTY_SESSION };

export function configureApiSession(session: Partial<ApiSession>): void {
  apiSession = { ...apiSession, ...session };
}

export function resetApiSession(): void {
  apiSession = { ...EMPTY_SESSION };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function readString(source: Record<string, unknown>, key: string): string | undefined {
  const value = source[key];
  return typeof value === "string" ? value : undefined;
}

function readFieldErrors(source: Record<string, unknown>): ProblemFieldError[] {
  const raw = source.errors;
  if (!Array.isArray(raw)) {
    return [];
  }
  const fields: ProblemFieldError[] = [];
  for (const entry of raw) {
    if (!isRecord(entry)) continue;
    const location = readString(entry, "location");
    const message = readString(entry, "message");
    const type = readString(entry, "type");
    if (location !== undefined && message !== undefined && type !== undefined) {
      fields.push({ location, message, type });
    }
  }
  return fields;
}

async function problemFromResponse(response: Response): Promise<ApiError> {
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  const record = isRecord(body) ? body : {};
  const title = readString(record, "title") ?? (response.statusText || "Request failed");
  const detail = readString(record, "detail") ?? title;
  return new ApiError({
    status: response.status,
    title,
    detail,
    type: readString(record, "type") ?? "about:blank",
    errors: readFieldErrors(record),
    requestId: readString(record, "request_id") ?? response.headers.get("x-request-id"),
  });
}

export type HttpMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE";

export interface RequestOptions {
  method?: HttpMethod;
  body?: unknown;
  signal?: AbortSignal;
  timeoutMs?: number;
  /** Session requests attach project/CSRF headers and notify on 401. */
  authenticated?: boolean;
  /** Override the active project header for bootstrap requests such as /v1/auth/me. */
  projectId?: string | null;
}

const DEFAULT_TIMEOUT_MS = 30_000;
const UNSAFE_METHODS = new Set<HttpMethod>(["POST", "PUT", "PATCH", "DELETE"]);

function requestTimeoutError(): ApiError {
  return new ApiError({
    status: 0,
    title: "Request timed out",
    detail:
      "The Blackvariant API did not respond in time. Check that the server is running and retry.",
    type: "about:blank",
    errors: [],
    requestId: null,
  });
}

function callerAbortError(signal: AbortSignal): unknown {
  if (signal.reason !== undefined) return signal.reason;
  return new DOMException("The operation was aborted.", "AbortError");
}

function buildHeaders(
  method: HttpMethod,
  hasBody: boolean,
  authenticated: boolean,
  projectId: string | null,
): Record<string, string> {
  const headers: Record<string, string> = {
    Accept: "application/json",
  };
  if (hasBody) {
    headers["Content-Type"] = "application/json";
  }
  if (projectId) {
    headers["X-BV-Project-ID"] = projectId;
  }
  if (authenticated && UNSAFE_METHODS.has(method) && apiSession.csrfToken) {
    headers["X-CSRF-Token"] = apiSession.csrfToken;
  }
  return headers;
}

async function requestBody<T>(
  path: string,
  {
    method = "GET",
    body,
    signal,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    authenticated = true,
    projectId = authenticated ? apiSession.projectId : null,
  }: RequestOptions,
  read: (response: Response) => Promise<T>,
): Promise<T> {
  const headers = buildHeaders(method, body !== undefined, authenticated, projectId);

  const controller = new AbortController();
  let timedOut = false;
  const timer = window.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const abortFromCaller = () => controller.abort(signal?.reason);
  if (signal) {
    if (signal.aborted) {
      controller.abort(signal.reason);
    } else {
      signal.addEventListener("abort", abortFromCaller, { once: true });
    }
  }

  try {
    let response: Response;
    try {
      response = await fetch(`${API_BASE}${path}`, {
        method,
        headers,
        credentials: "include",
        body: body === undefined ? undefined : JSON.stringify(body),
        signal: controller.signal,
      });
    } catch (error) {
      if (timedOut) throw requestTimeoutError();
      if (signal?.aborted) throw callerAbortError(signal);
      if (error instanceof DOMException && error.name === "AbortError") throw error;
      throw new ApiError({
        status: 0,
        title: "Network error",
        detail: "Could not reach the Blackvariant API. Check that the server is running and retry.",
        type: "about:blank",
        errors: [],
        requestId: null,
      });
    }

    if (!response.ok) {
      const apiError = await problemFromResponse(response);
      if (timedOut) throw requestTimeoutError();
      if (signal?.aborted) throw callerAbortError(signal);
      if (apiError.status === 401 && authenticated) {
        apiSession.onUnauthorized?.();
      }
      throw apiError;
    }

    try {
      const parsed = await read(response);
      if (timedOut) throw requestTimeoutError();
      if (signal?.aborted) throw callerAbortError(signal);
      return parsed;
    } catch (error) {
      if (error instanceof ApiError) throw error;
      if (timedOut) throw requestTimeoutError();
      if (signal?.aborted) throw callerAbortError(signal);
      if (error instanceof DOMException && error.name === "AbortError") throw error;
      if (response.status === 204) return undefined as T;
      throw new ApiError({
        status: response.status,
        title: "Invalid response",
        detail: "The Blackvariant API returned a response that could not be read.",
        type: "about:blank",
        errors: [],
        requestId: response.headers.get("x-request-id"),
      });
    }
  } finally {
    window.clearTimeout(timer);
    signal?.removeEventListener("abort", abortFromCaller);
  }
}

export function requestJson<T>(path: string, options: RequestOptions = {}): Promise<T> {
  return requestBody(path, options, async (response) => (await response.json()) as T);
}

export function requestText(path: string, options: RequestOptions = {}): Promise<string> {
  return requestBody(path, options, (response) => response.text());
}

export function requestNoContent(path: string, options: RequestOptions = {}): Promise<void> {
  return requestBody(path, options, async () => undefined);
}
