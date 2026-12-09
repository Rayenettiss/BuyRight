import { api } from "@/lib/api/client";
import { isApiError, networkError, toApiError } from "@/lib/api/errors";
import type { components } from "@/types/api";

export type ShopLinkResult = components["schemas"]["ShopLinkOut"];

/** The query key of the public shop list (every shop BuyRight can read). */
export const SHOPS_KEY = ["catalog", "shops"] as const;

/** Every shop BuyRight supports. */
export async function getSupportedShops() {
  const { data, error } = await api.GET("/api/v1/catalog/shops");
  if (error) throw error;
  return data;
}

/**
 * Adds a shop from a link. A known shop is added to the user's shops; an unknown
 * one is read for a few product pages first (up to 20 s) and added only if that
 * works. A refusal is a typed ApiError (SHOP_NOT_SUPPORTED, with the reason).
 */
export async function addShopLink(url: string): Promise<ShopLinkResult> {
  try {
    const { data, error, response } = await api.POST("/api/v1/me/shops/link", {
      body: { url },
    });
    if (error) throw toApiError(error, response.status);
    if (!data) throw networkError();
    return data;
  } catch (error) {
    if (isApiError(error)) throw error;
    throw networkError();
  }
}

/** What to tell the user after a shop was added. */
export function shopLinkMessage(result: ShopLinkResult): string {
  if (result.status === "added") {
    const count = result.products_found;
    return `Shop added: ${count} product${count === 1 ? "" : "s"} found.`;
  }
  return `${result.shop.name} is already in BuyRight. We added it to your shops.`;
}
