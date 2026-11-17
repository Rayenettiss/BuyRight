import type { components } from "@/types/api";

export const VERDICT_STATUSES = ["fits", "stretch", "over"] as const;

export type VerdictStatus = (typeof VERDICT_STATUSES)[number];
export type VerdictFilter = VerdictStatus | "no-verdict" | "all";
export type ProductSortOrder =
  | "default"
  | "price-ascending"
  | "price-descending"
  | "name-ascending";

/** Presentation shape for the temporary M5-07 results fixture. */
export interface ProductResult {
  id: string;
  name: string;
  brand: string;
  imageUrl: string | null;
  price: number;
  currency: string;
  shopName: string;
  verdict: VerdictStatus;
  detailHref: string;
}

/** A real recommended product returned by GET /api/v1/products. */
export type ProductListItem = components["schemas"]["ProductListItem"];
export type ProductListPage = components["schemas"]["ProductListPage"];
export type ApiProductSort = components["schemas"]["ProductSort"];

/** Product detail returned by the authenticated M5-04 endpoint. */
export type ProductDetail = components["schemas"]["ProductDetail"];
export type ProductOffer = components["schemas"]["OfferRead"];
export type ProductVerdict = components["schemas"]["Verdict"];

const API_VERDICT_TO_STATUS: Record<ProductVerdict, VerdictStatus> = {
  in_budget: "fits",
  stretch: "stretch",
  over_budget: "over",
};

const STATUS_TO_API_VERDICT: Record<VerdictStatus, ProductVerdict> = {
  fits: "in_budget",
  stretch: "stretch",
  over: "over_budget",
};

export function toVerdictStatus(verdict: ProductVerdict | null): VerdictStatus | null {
  return verdict === null ? null : API_VERDICT_TO_STATUS[verdict];
}

export function toApiVerdict(status: VerdictStatus): ProductVerdict {
  return STATUS_TO_API_VERDICT[status];
}
