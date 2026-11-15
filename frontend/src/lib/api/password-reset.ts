import { API_URL } from "./config";
import { networkError, toApiError } from "./errors";

/*
 * Hand-written helpers for the password-reset endpoints (backend task BR-13).
 * They are not in src/types/api.d.ts until `npm run gen:api` is run against a
 * backend that has them; switch to the typed `api` client then.
 *
 *   POST /api/v1/auth/forgot-password  {email}           -> 202 (always)
 *   POST /api/v1/auth/reset-password   {token, password} -> 204
 *   errors: {"error": {"code", "message", "field"?}}
 */

async function post(path: string, body: unknown): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw networkError();
  }
  if (response.ok) return;
  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    // Non-JSON error body: toApiError falls back to a generic error.
  }
  throw toApiError(payload, response.status);
}

export function requestPasswordReset(email: string): Promise<void> {
  return post("/api/v1/auth/forgot-password", { email });
}

export function resetPassword(token: string, password: string): Promise<void> {
  return post("/api/v1/auth/reset-password", { token, password });
}
