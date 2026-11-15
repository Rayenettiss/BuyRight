import createClient from "openapi-fetch";
import { API_URL } from "@/lib/api/config";
import type { paths } from "@/types/api";
import { clearTokens, getTokens, updateTokens } from "./storage";

// A client without the auth middleware, so a failing refresh cannot loop.
const plainClient = createClient<paths>({ baseUrl: API_URL });

export type RefreshOutcome = "refreshed" | "rejected" | "unreachable";

let inflight: Promise<RefreshOutcome> | null = null;

async function runRefresh(): Promise<RefreshOutcome> {
  const tokens = getTokens();
  if (!tokens) return "rejected";
  try {
    const { data } = await plainClient.POST("/api/v1/auth/refresh", {
      body: { refresh_token: tokens.refreshToken },
    });
    if (!data) {
      clearTokens();
      return "rejected";
    }
    updateTokens({
      accessToken: data.access_token,
      refreshToken: data.refresh_token,
    });
    return "refreshed";
  } catch {
    return "unreachable";
  }
}

/** Refreshes the token pair. Concurrent callers share one in-flight request. */
export function refreshSession(): Promise<RefreshOutcome> {
  if (!inflight) {
    inflight = runRefresh().finally(() => {
      inflight = null;
    });
  }
  return inflight;
}
