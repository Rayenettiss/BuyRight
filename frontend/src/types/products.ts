export const VERDICT_STATUSES = ["fits", "stretch", "over"] as const;

export type VerdictStatus = (typeof VERDICT_STATUSES)[number];
export type VerdictFilter = VerdictStatus | "all";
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
