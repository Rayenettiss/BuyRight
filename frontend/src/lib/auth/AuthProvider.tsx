"use client";

import {
  useCallback,
  useMemo,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import { api } from "@/lib/api/client";
import { networkError, toApiError } from "@/lib/api/errors";
import {
  clearTokens,
  getSessionStatus,
  setTokens,
  subscribe,
  type SessionStatus,
} from "./storage";
import { AuthContext, type AuthContextValue } from "./AuthContext";

function getServerStatus(): SessionStatus {
  return "loading";
}

interface AuthProviderProps {
  children: ReactNode;
}

export function AuthProvider({ children }: AuthProviderProps) {
  const status = useSyncExternalStore(subscribe, getSessionStatus, getServerStatus);

  const login = useCallback(
    async (email: string, password: string, remember: boolean) => {
      let result;
      try {
        result = await api.POST("/api/v1/auth/login", { body: { email, password } });
      } catch {
        throw networkError();
      }
      if (!result.data) {
        throw toApiError(result.error, result.response.status);
      }
      setTokens(
        {
          accessToken: result.data.access_token,
          refreshToken: result.data.refresh_token,
        },
        remember,
      );
    },
    [],
  );

  const register = useCallback(
    async (email: string, password: string, remember: boolean) => {
      let result;
      try {
        result = await api.POST("/api/v1/auth/register", { body: { email, password } });
      } catch {
        throw networkError();
      }
      if (!result.data) {
        throw toApiError(result.error, result.response.status);
      }
      setTokens(
        {
          accessToken: result.data.access_token,
          refreshToken: result.data.refresh_token,
        },
        remember,
      );
    },
    [],
  );

  const logout = useCallback(async () => {
    try {
      await api.POST("/api/v1/auth/logout");
    } catch {
      // The server is stateless: failing to reach it must not keep the user signed in.
    } finally {
      clearTokens();
    }
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      isAuthenticated: status === "authenticated",
      login,
      register,
      logout,
    }),
    [status, login, register, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
