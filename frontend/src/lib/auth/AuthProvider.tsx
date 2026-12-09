"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api/client";
import { networkError, toApiError } from "@/lib/api/errors";
import {
  clearPerUserBrowserState,
  clearTokens,
  getSessionStatus,
  getSessionUserId,
  setTokens,
  subscribe,
  type SessionStatus,
} from "./storage";
import { AuthContext, type AuthContextValue } from "./AuthContext";

function getServerStatus(): SessionStatus {
  return "loading";
}

function getServerUserId(): string | null {
  return null;
}

interface AuthProviderProps {
  children: ReactNode;
}

export function AuthProvider({ children }: AuthProviderProps) {
  const status = useSyncExternalStore(subscribe, getSessionStatus, getServerStatus);
  const userId = useSyncExternalStore(subscribe, getSessionUserId, getServerUserId);
  const queryClient = useQueryClient();

  /*
   * Nothing cached for one account may show for the next one: the query cache
   * (profile, setup state, amounts) and per-account browser keys (scan job)
   * are dropped whenever the signed-in account changes. login, register and
   * logout do it before the tokens change; the effect covers another tab
   * switching account.
   */
  const resetAccountState = useCallback(() => {
    // resetQueries drops every cached answer and refetches the ones on screen
    // (clear() would leave mounted queries waiting forever).
    void queryClient.resetQueries();
    clearPerUserBrowserState();
  }, [queryClient]);

  // Another tab signed out or into another account. A first id after loading
  // (null while hydrating) is not a switch: only a change from a known account.
  const lastUserId = useRef<string | null>(null);
  useEffect(() => {
    if (lastUserId.current !== null && lastUserId.current !== userId) {
      resetAccountState();
    }
    lastUserId.current = userId;
  }, [userId, resetAccountState]);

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
      resetAccountState();
      setTokens(
        {
          accessToken: result.data.access_token,
          refreshToken: result.data.refresh_token,
        },
        remember,
      );
    },
    [resetAccountState],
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
      resetAccountState();
      setTokens(
        {
          accessToken: result.data.access_token,
          refreshToken: result.data.refresh_token,
        },
        remember,
      );
    },
    [resetAccountState],
  );

  const logout = useCallback(async () => {
    try {
      await api.POST("/api/v1/auth/logout");
    } catch {
      // The server is stateless: failing to reach it must not keep the user signed in.
    } finally {
      clearTokens();
      resetAccountState();
    }
  }, [resetAccountState]);

  // After the account is deleted: no /auth/logout (the user no longer exists, a 401
  // would go through the refresh middleware).
  const endSession = useCallback(() => {
    clearTokens();
    resetAccountState();
  }, [resetAccountState]);

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      isAuthenticated: status === "authenticated",
      login,
      register,
      logout,
      endSession,
    }),
    [status, login, register, logout, endSession],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
