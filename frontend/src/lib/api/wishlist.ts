import { api } from "@/lib/api/client";
import { isApiError, networkError, toApiError } from "@/lib/api/errors";
import type { components } from "@/types/api";

/** GET /api/v1/wishlist (M6-06). */
export type WishlistItem = components["schemas"]["WishlistItemRead"];
export type WishlistPage = components["schemas"]["WishlistPage"];

export const wishlistQueryKeys = {
  all: ["wishlist"] as const,
  list: ["wishlist", "list"] as const,
  /** Saved product ids: the filled hearts on product cards. */
  ids: ["wishlist", "ids"] as const,
};

async function call<T>(
  request: () => Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  try {
    const { data, error, response } = await request();
    if (error) throw toApiError(error, response.status);
    if (data === undefined) throw networkError();
    return data;
  } catch (error) {
    if (isApiError(error)) throw error;
    throw networkError();
  }
}

export function getWishlist(): Promise<WishlistPage> {
  return call(() => api.GET("/api/v1/wishlist"));
}

export async function getWishlistIds(): Promise<number[]> {
  const data = await call(() => api.GET("/api/v1/wishlist/ids"));
  return data.product_ids;
}

/** Saves a product; returns every saved id. Saving it twice is harmless. */
export async function addToWishlist(productId: number): Promise<number[]> {
  const data = await call(() => api.POST("/api/v1/wishlist", { body: { product_id: productId } }));
  return data.product_ids;
}

export async function removeFromWishlist(productId: number): Promise<void> {
  try {
    const { error, response } = await api.DELETE("/api/v1/wishlist/{product_id}", {
      params: { path: { product_id: productId } },
    });
    // 404: it was not saved any more, which is what the user wanted.
    if (response.status === 404) return;
    if (error || !response.ok) throw toApiError(error, response.status);
  } catch (error) {
    if (isApiError(error)) throw error;
    throw networkError();
  }
}
