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

import { endSession, fetchPublicContext, fetchSession, signInWithPassword } from "../api/auth";
import { ApiError, configureApiSession, resetApiSession } from "../api/client";
import type { AuthMeResponse, AuthUser, ProjectAccess, Role } from "../api/types";

export const ACTIVE_PROJECT_STORAGE_KEY = "bv-active-project";

export interface AuthSession {
  user: AuthUser | null;
  projects: ProjectAccess[];
  activeProjectId: string | null;
  csrfToken: string;
  /** Guest visitors read the public project without signing in. */
  guest?: boolean;
}

export type AuthStatus = "loading" | "authenticated" | "anonymous" | "guest";

interface AuthContextValue {
  status: AuthStatus;
  session: AuthSession | null;
  user: AuthUser | null;
  projects: ProjectAccess[];
  activeProject: ProjectAccess | null;
  activeProjectId: string | null;
  role: Role | null;
  canWrite: boolean;
  guest: boolean;
  /** Public project available for anonymous read-only browsing, if enabled. */
  previewProject: ProjectAccess | null;
  sessionExpired: boolean;
  bootstrapError: string | null;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  selectProject: (projectId: string) => void;
  refreshSession: () => Promise<void>;
  retryBootstrap: () => void;
  showSignIn: () => void;
  resumeGuestPreview: () => void;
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

function guestSession(preview: ProjectAccess): AuthSession {
  const readOnly: ProjectAccess = { ...preview, role: "viewer" };
  return {
    user: null,
    projects: [readOnly],
    activeProjectId: readOnly.project_id,
    csrfToken: "",
    guest: true,
  };
}

async function loadPreviewProject(signal?: AbortSignal): Promise<ProjectAccess | null> {
  try {
    const context = await fetchPublicContext(signal);
    if (!context.enabled || context.project === null) return null;
    return { ...context.project, role: "viewer" };
  } catch {
    return null;
  }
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
      if (initialSession === null) return "anonymous";
      return initialSession.guest === true ? "guest" : "authenticated";
    }
    return "loading";
  });
  const [previewProject, setPreviewProject] = useState<ProjectAccess | null>(() =>
    initialSession?.guest === true ? (initialSession.projects[0] ?? null) : null,
  );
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
        setPreviewProject(null);
        setStatus("authenticated");
        setBootstrapError(null);
        setSessionExpired(false);
      } catch (error) {
        if (!active || (error instanceof DOMException && error.name === "AbortError")) return;
        if (error instanceof ApiError && error.status === 401) {
          const preview = await loadPreviewProject(controller.signal);
          if (!active || controller.signal.aborted) return;
          setSessionExpired(false);
          setBootstrapError(null);
          if (preview !== null) {
            const next = guestSession(preview);
            sessionRef.current = next;
            setPreviewProject(preview);
            setSession(next);
            setStatus("guest");
          } else {
            sessionRef.current = null;
            setPreviewProject(null);
            setSession(null);
            setStatus("anonymous");
          }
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
      sessionRef.current = next;
      setPreviewProject(null);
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
    }
    queryClient.clear();
    const preview = await loadPreviewProject();
    setSessionExpired(false);
    setBootstrapError(null);
    if (preview !== null) {
      const next = guestSession(preview);
      sessionRef.current = next;
      setPreviewProject(preview);
      setSession(next);
      setStatus("guest");
    } else {
      sessionRef.current = null;
      setPreviewProject(null);
      setSession(null);
      setStatus("anonymous");
    }
  }, [queryClient]);

  const showSignIn = useCallback(() => {
    if (sessionRef.current?.guest !== true) return;
    sessionRef.current = null;
    setSession(null);
    setStatus("anonymous");
  }, []);

  const resumeGuestPreview = useCallback(() => {
    if (previewProject === null) return;
    const next = guestSession(previewProject);
    sessionRef.current = next;
    setSession(next);
    setStatus("guest");
  }, [previewProject]);

  const selectProject = useCallback(
    (projectId: string) => {
      const current = sessionRef.current;
      if (current === null || current.guest === true) return;
      if (current.activeProjectId === projectId) return;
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
    if (current === null || current.guest === true) return;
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
    csrfToken: session?.csrfToken || null,
    projectId: session?.activeProjectId ?? null,
    onUnauthorized: session && session.guest !== true ? handleUnauthorized : null,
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
      guest: session?.guest === true,
      previewProject,
      sessionExpired,
      bootstrapError,
      signIn,
      signOut,
      selectProject,
      refreshSession,
      retryBootstrap,
      showSignIn,
      resumeGuestPreview,
    }),
    [
      status,
      session,
      activeProject,
      previewProject,
      sessionExpired,
      bootstrapError,
      signIn,
      signOut,
      selectProject,
      refreshSession,
      retryBootstrap,
      showSignIn,
      resumeGuestPreview,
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
