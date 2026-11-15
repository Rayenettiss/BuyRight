import type { Middleware } from "openapi-fetch";
import { refreshSession } from "./refresh";
import { clearTokens, getTokens } from "./storage";

const PUBLIC_AUTH_PATHS: ReadonlySet<string> = new Set([
  "/api/v1/auth/register",
  "/api/v1/auth/login",
  "/api/v1/auth/refresh",
]);

interface PendingRequest {
  copy: Request;
  sentToken: string | null;
}

const pending = new Map<string, PendingRequest>();

function withToken(source: Request, token: string): Request {
  const retry = source.clone();
  retry.headers.set("Authorization", `Bearer ${token}`);
  return retry;
}

/**
 * Adds the bearer token to API calls. On a 401 from a protected endpoint it
 * refreshes the session once (shared between concurrent requests) and retries
 * the original request. If the refresh is rejected the session is cleared, and
 * the AuthGuard sends the user to /login.
 */
export const authMiddleware: Middleware = {
  onRequest({ request, schemaPath, id }) {
    if (PUBLIC_AUTH_PATHS.has(schemaPath)) return request;
    const token = getTokens()?.accessToken ?? null;
    if (token) request.headers.set("Authorization", `Bearer ${token}`);
    pending.set(id, { copy: request.clone(), sentToken: token });
    return request;
  },

  async onResponse({ response, id }) {
    const entry = pending.get(id);
    pending.delete(id);
    if (!entry || response.status !== 401) return undefined;

    const current = getTokens()?.accessToken ?? null;
    if (current && current !== entry.sentToken) {
      // Another request already refreshed the session: just retry.
      return fetch(withToken(entry.copy, current));
    }

    const outcome = await refreshSession();
    if (outcome === "unreachable") return undefined;
    const refreshed = getTokens()?.accessToken ?? null;
    if (outcome === "rejected" || !refreshed) {
      clearTokens();
      return undefined;
    }
    return fetch(withToken(entry.copy, refreshed));
  },

  onError({ id }) {
    pending.delete(id);
    return undefined;
  },
};
