import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { listRuns } from "../api/runs";

export const API_KEY_STORAGE_KEY = "bv-api-key";

interface AuthContextValue {
  apiKey: string | null;
  connect: (rawKey: string) => Promise<void>;
  disconnect: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function readStoredKey(): string | null {
  try {
    return window.sessionStorage.getItem(API_KEY_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [apiKey, setApiKey] = useState<string | null>(readStoredKey);
  const queryClient = useQueryClient();

  const connect = useCallback(
    async (rawKey: string) => {
      const key = rawKey.trim();
      if (!key) {
        throw new Error("Enter a project API key.");
      }
      await listRuns(key, { limit: 1 });
      try {
        window.sessionStorage.setItem(API_KEY_STORAGE_KEY, key);
      } catch {
        // Session storage can be unavailable; the key still works for this tab.
      }
      queryClient.clear();
      setApiKey(key);
    },
    [queryClient],
  );

  const disconnect = useCallback(() => {
    try {
      window.sessionStorage.removeItem(API_KEY_STORAGE_KEY);
    } catch {
      // Nothing to clean up if storage is unavailable.
    }
    queryClient.clear();
    setApiKey(null);
  }, [queryClient]);

  const value = useMemo(() => ({ apiKey, connect, disconnect }), [apiKey, connect, disconnect]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (value === null) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return value;
}

export function useRequiredApiKey(): string {
  const { apiKey } = useAuth();
  if (apiKey === null) {
    throw new Error("useRequiredApiKey used without a connected API key");
  }
  return apiKey;
}
