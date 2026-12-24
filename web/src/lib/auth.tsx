import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useQueryClient } from "@tanstack/react-query";

import { endSession, fetchSession, signInWithPassword } from "../api/auth";
import { ApiError, configureApiSession, resetApiSession } from "../api/client";
import type { AuthMeResponse, AuthUser, ProjectAccess, Role } from "../api/types";

export const ACTIVE_PROJECT_STORAGE_KEY = "bv-active-project";

export interface AuthSession {
  user: AuthUser;
  projects: ProjectAccess[];
  activeProjectId: string | null;
  csrfToken: string;
}

export type AuthStatus = "loading" | "authenticated" | "anonymous";

interface AuthContextValue {
  status: AuthStatus;
  session: AuthSession | null;
  user: AuthUser | null;
  projects: ProjectAccess[];
  activeProject: ProjectAccess | null;
  activeProjectId: string | null;
  role: Role | null;
  canWrite: boolean;
  sessionExpired: boolean;
  bootstrapError: string | null;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  selectProject: (projectId: string) => void;
  refreshSession: () => Promise<void>;
  retryBootstrap: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function readStoredProjectId(): string | null {
  try {
    return window.localStorage.getItem(ACTIVE_PROJECT_STORAGE_KEY);
  } catch {
    return null;
  }
}

function writeStoredProjectId(projectId: string | null): void {
  try {
    if (projectId === null) {
      window.localStorage.removeItem(ACTIVE_PROJECT_STORAGE_KEY);
    } else {
      window.localStorage.setItem(ACTIVE_PROJECT_STORAGE_KEY, projectId);
    }
  } catch {
    // Storage can be unavailable; project selection still works for this session.
  }
}

function resolveProjectId(me: AuthMeResponse, preferredId: string | null): string | null {
  if (preferredId !== null && me.projects.some((project) => project.project_id === preferredId)) {
    return preferredId;
  }
  if (me.active_project_id !== null) {
    return me.active_project_id;
  }
  return me.projects[0]?.project_id ?? null;
}

function sessionFromMe(me: AuthMeResponse, preferredId: string | null): AuthSession {
  return {
    user: me.user,
    projects: me.projects,
    activeProjectId: resolveProjectId(me, preferredId),
    csrfToken: me.csrf_token,
  };
}

function bootstrapFailureMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 0) {
      return "Could not reach the Blackvariant API. Check that the server is running and retry.";
    }
    if (error.status === 503) {
      return "Security services are temporarily unavailable. Try again shortly.";
    }
    return error.detail;
  }
  return "Could not restore your session. Try again.";
}

interface AuthProviderProps {
  children: ReactNode;
  /** Test seam: skips the /v1/auth/me bootstrap when provided. */
  initialSession?: AuthSession | null;
}

export function AuthProvider({ children, initialSession }: AuthProviderProps) {
  const queryClient = useQueryClient();
  const [session, setSession] = useState<AuthSession | null>(initialSession ?? null);
  const [status, setStatus] = useState<AuthStatus>(() => {
    if (initialSession !== undefined) {
      return initialSession === null ? "anonymous" : "authenticated";
    }
    return "loading";
  });
  const [sessionExpired, setSessionExpired] = useState(false);
  const [bootstrapError, setBootstrapError] = useState<string | null>(null);
  const [bootstrapAttempt, setBootstrapAttempt] = useState(0);
  const sessionRef = useRef<AuthSession | null>(session);
  sessionRef.current = session;

  const handleUnauthorized = useCallback(() => {
    if (sessionRef.current === null) return;
    sessionRef.current = null;
    setSession(null);
    setStatus("anonymous");
    setSessionExpired(true);
    queryClient.clear();
  }, [queryClient]);

  const retryBootstrap = useCallback(() => {
    setBootstrapError(null);
    setStatus("loading");
    setBootstrapAttempt((attempt) => attempt + 1);
  }, []);

  useEffect(() => {
    if (initialSession !== undefined) return;
    const controller = new AbortController();
    let active = true;

    async function bootstrap() {
      const storedProjectId = readStoredProjectId();
      try {
        let me: AuthMeResponse;
        try {
          me = await fetchSession(storedProjectId, controller.signal);
        } catch (error) {
          if (
            error instanceof ApiError &&
            error.status === 403 &&
            storedProjectId !== null &&
            !controller.signal.aborted
          ) {
            writeStoredProjectId(null);
            me = await fetchSession(null, controller.signal);
          } else {
            throw error;
          }
        }
        if (!active) return;
        setSession(sessionFromMe(me, storedProjectId));
        setStatus("authenticated");
        setBootstrapError(null);
        setSessionExpired(false);
      } catch (error) {
        if (!active || (error instanceof DOMException && error.name === "AbortError")) return;
        if (error instanceof ApiError && error.status === 401) {
          setSession(null);
          setStatus("anonymous");
          setSessionExpired(false);
          setBootstrapError(null);
          return;
        }
        setSession(null);
        setStatus("anonymous");
        setSessionExpired(false);
        setBootstrapError(bootstrapFailureMessage(error));
      }
    }

    void bootstrap();
    return () => {
      active = false;
      controller.abort();
    };
  }, [initialSession, bootstrapAttempt]);

  const signIn = useCallback(
    async (email: string, password: string) => {
      const normalizedEmail = email.trim();
      if (!normalizedEmail) {
        throw new Error("Enter your email address.");
      }
      if (!password) {
        throw new Error("Enter your password.");
      }
      const me = await signInWithPassword(normalizedEmail, password);
      const storedProjectId = readStoredProjectId();
      const next = sessionFromMe(me, storedProjectId);
      queryClient.clear();
      setSession(next);
      setStatus("authenticated");
      setSessionExpired(false);
      setBootstrapError(null);
    },
    [queryClient],
  );

  const signOut = useCallback(async () => {
    try {
      await endSession();
    } catch {
      // Local session state is cleared even if the server is unreachable.
    } finally {
      sessionRef.current = null;
      setSession(null);
      setStatus("anonymous");
      setSessionExpired(false);
      queryClient.clear();
    }
  }, [queryClient]);

  const selectProject = useCallback(
    (projectId: string) => {
      const current = sessionRef.current;
      if (current === null || current.activeProjectId === projectId) return;
      if (!current.projects.some((project) => project.project_id === projectId)) return;
      const next = { ...current, activeProjectId: projectId };
      sessionRef.current = next;
      writeStoredProjectId(projectId);
      setSession(next);
      queryClient.clear();
    },
    [queryClient],
  );

  const refreshSession = useCallback(async () => {
    const current = sessionRef.current;
    if (current === null) return;
    try {
      let me: AuthMeResponse;
      try {
        me = await fetchSession(current.activeProjectId);
      } catch (error) {
        if (error instanceof ApiError && error.status === 403) {
          writeStoredProjectId(null);
          me = await fetchSession(null);
        } else {
          throw error;
        }
      }
      const next = sessionFromMe(me, current.activeProjectId);
      writeStoredProjectId(next.activeProjectId);
      queryClient.clear();
      setSession(next);
      setStatus("authenticated");
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        handleUnauthorized();
      }
    }
  }, [handleUnauthorized, queryClient]);

  useEffect(() => () => resetApiSession(), []);

  const activeProject = useMemo(
    () =>
      session?.projects.find((project) => project.project_id === session.activeProjectId) ?? null,
    [session],
  );

  configureApiSession({
    csrfToken: session?.csrfToken ?? null,
    projectId: session?.activeProjectId ?? null,
    onUnauthorized: session ? handleUnauthorized : null,
  });

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      session,
      user: session?.user ?? null,
      projects: session?.projects ?? [],
      activeProject,
      activeProjectId: session?.activeProjectId ?? null,
      role: activeProject?.role ?? null,
      canWrite: activeProject?.role === "member" || activeProject?.role === "owner",
      sessionExpired,
      bootstrapError,
      signIn,
      signOut,
      selectProject,
      refreshSession,
      retryBootstrap,
    }),
    [
      status,
      session,
      activeProject,
      sessionExpired,
      bootstrapError,
      signIn,
      signOut,
      selectProject,
      refreshSession,
      retryBootstrap,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (value === null) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return value;
}
