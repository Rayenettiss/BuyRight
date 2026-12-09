import { api } from "@/lib/api/client";
import { isApiError, networkError, toApiError } from "@/lib/api/errors";
import type { components } from "@/types/api";

/** GET /api/v1/auth/me and POST /api/v1/auth/delete-account (M7-06). */
export type CurrentUser = components["schemas"]["UserRead"];
export type DeleteAccountBody = components["schemas"]["DeleteAccountRequest"];

export const ME_KEY = ["auth", "me"] as const;

export async function getMe(): Promise<CurrentUser> {
  try {
    const result = await api.GET("/api/v1/auth/me");
    if (result.data === undefined) throw toApiError(result.error, result.response.status);
    return result.data;
  } catch (error) {
    if (isApiError(error)) throw error;
    throw networkError();
  }
}

/** Deletes the account and everything it owns. Throws an ApiError (400 on a wrong secret). */
export async function deleteAccount(body: DeleteAccountBody): Promise<void> {
  try {
    const { error, response } = await api.POST("/api/v1/auth/delete-account", { body });
    if (error || !response.ok) throw toApiError(error, response.status);
  } catch (error) {
    if (isApiError(error)) throw error;
    throw networkError();
  }
}
