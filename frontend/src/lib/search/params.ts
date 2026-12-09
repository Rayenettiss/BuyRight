import { z } from "zod";

import type { MatchMode, SearchMode, SearchRequest } from "@/types/search";

export const PAGE_SIZE = 20;
export const MIN_SIMILARITY = 0.3;
export const MAX_SIMILARITY = 0.9;
export const DEFAULT_SIMILARITY = 0.5;

export const searchFormSchema = z.object({
  q: z.string().trim().min(1, "Type what you are looking for.").max(500, "Use 500 characters or fewer."),
  /** Amount in DT. Empty = what the user can spend now (the server applies it). */
  maxPrice: z.number("Enter an amount in DT.").min(0, "The amount cannot be negative.").max(10_000_000, "That amount is too large.").optional(),
  categoryId: z.number().int().positive().optional(),
  shopIds: z.array(z.number().int().positive()).min(1, "Pick at least one shop."),
  match: z.enum(["exact", "similar"]),
  minSimilarity: z.number().min(MIN_SIMILARITY).max(0.95),
  mode: z.enum(["new", "existing"]),
});

export type SearchFormValues = z.infer<typeof searchFormSchema>;

/**
 * What the URL says about a search. `shopIds` is null when the URL has no
 * shops: the form then starts from the user's own shops and a search sent
 * from such a URL leaves shop_ids out (the server uses the user's shops).
 */
export interface SearchParamsState {
  q: string;
  maxPrice?: number;
  categoryId?: number;
  shopIds: number[] | null;
  match: MatchMode;
  minSimilarity: number;
  mode: SearchMode;
  /** The saved search (?id=): paging and filters read it, nothing runs again. */
  id: number | null;
  /** The URL carries filters (it was made by the form), not only words. */
  hasFilters: boolean;
}

const FILTER_KEYS = ["max", "cat", "shops", "match", "sim", "mode"] as const;

export function cleanQuery(text: string): string {
  return text.trim().replace(/\s+/g, " ");
}

function positiveInt(value: string | null): number | undefined {
  return value && /^\d+$/.test(value) && Number(value) > 0 ? Number(value) : undefined;
}

export function clampSimilarity(value: number): number {
  if (!Number.isFinite(value)) return DEFAULT_SIMILARITY;
  return Math.round(Math.min(Math.max(value, MIN_SIMILARITY), MAX_SIMILARITY) * 20) / 20;
}

export function fromSearchParams(params: URLSearchParams): SearchParamsState {
  const max = params.get("max");
  const maxPrice = max !== null && max !== "" && Number.isFinite(Number(max)) && Number(max) >= 0 ? Number(max) : undefined;
  const shopsRaw = params.get("shops");
  const shopIds = shopsRaw
    ? shopsRaw.split(",").map((part) => positiveInt(part.trim())).filter((id): id is number => id !== undefined)
    : [];
  const sim = params.get("sim");
  return {
    q: cleanQuery(params.get("q") ?? ""),
    maxPrice,
    categoryId: positiveInt(params.get("cat")),
    shopIds: shopIds.length > 0 ? [...new Set(shopIds)] : null,
    match: params.get("match") === "exact" ? "exact" : "similar",
    minSimilarity: sim === null ? DEFAULT_SIMILARITY : clampSimilarity(Number(sim)),
    mode: params.get("mode") === "existing" ? "existing" : "new",
    id: positiveInt(params.get("id")) ?? null,
    hasFilters: FILTER_KEYS.some((key) => params.has(key)),
  };
}

type FormLike = Pick<SearchParamsState, "q" | "maxPrice" | "categoryId" | "match" | "minSimilarity" | "mode"> & {
  shopIds: number[] | null;
  id?: number | null;
};

export function toSearchParams(form: FormLike): URLSearchParams {
  const params = new URLSearchParams();
  params.set("q", cleanQuery(form.q));
  if (form.maxPrice !== undefined) params.set("max", String(form.maxPrice));
  if (form.categoryId !== undefined) params.set("cat", String(form.categoryId));
  if (form.shopIds && form.shopIds.length > 0) params.set("shops", [...form.shopIds].sort((a, b) => a - b).join(","));
  params.set("match", form.match);
  if (form.match === "similar") params.set("sim", String(clampSimilarity(form.minSimilarity)));
  params.set("mode", form.mode);
  if (form.id) params.set("id", String(form.id));
  return params;
}

/** The POST body. The mode is always sent: it also turns on the automatic price cap. */
export function toRequest(form: FormLike): SearchRequest {
  const request: SearchRequest = {
    q: cleanQuery(form.q),
    match: form.match,
    mode: form.mode,
    page: 1,
    page_size: PAGE_SIZE,
  };
  if (form.maxPrice !== undefined) request.max_price = String(form.maxPrice);
  if (form.categoryId !== undefined) request.category_id = form.categoryId;
  if (form.shopIds && form.shopIds.length > 0) request.shop_ids = [...form.shopIds].sort((a, b) => a - b);
  if (form.match === "similar") request.min_similarity = clampSimilarity(form.minSimilarity);
  return request;
}

/** A stable text for a request: the key of the one POST of a submit. */
export function requestKey(request: SearchRequest): string {
  return JSON.stringify(request);
}
