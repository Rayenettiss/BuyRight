import { z } from "zod";

import type { MatchMode, SearchMode, SearchPage, SearchRequest } from "@/types/search";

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
  // Understood from a sentence (M7-08). Not form fields: set when the sentence is read.
  minPrice: z.number().min(0).optional(),
  includeBrands: z.array(z.string().max(40)).max(5).optional(),
  excludeBrands: z.array(z.string().max(40)).max(5).optional(),
  mustHave: z.array(z.string().max(40)).max(6).optional(),
  /** What the user typed, when `q` holds only the product words. */
  label: z.string().max(200).optional(),
  /** The constraints were read by AI (a note is shown). */
  ai: z.boolean().optional(),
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
  minPrice?: number;
  includeBrands: string[];
  excludeBrands: string[];
  mustHave: string[];
  /** The sentence the user typed; `q` then holds the product words. */
  label?: string;
  /** The constraints in the URL were read by AI. */
  ai: boolean;
  /** The saved search (?id=): paging and filters read it, nothing runs again. */
  id: number | null;
  /** The URL carries filters (it was made by the form), not only words. */
  hasFilters: boolean;
}

const FILTER_KEYS = ["max", "min", "cat", "shops", "match", "sim", "mode", "inc", "exc", "must"] as const;

export function cleanQuery(text: string): string {
  return text.trim().replace(/\s+/g, " ");
}

function positiveInt(value: string | null): number | undefined {
  return value && /^\d+$/.test(value) && Number(value) > 0 ? Number(value) : undefined;
}

function nonNegative(value: string | null): number | undefined {
  return value !== null && value !== "" && Number.isFinite(Number(value)) && Number(value) >= 0 ? Number(value) : undefined;
}

/** A comma list from the URL: trimmed, no empty or repeated words. */
function listOf(value: string | null, limit: number): string[] {
  if (!value) return [];
  const words = value.split(",").map((part) => part.trim().slice(0, 40)).filter(Boolean);
  return [...new Set(words)].slice(0, limit);
}

/** A list for the URL: a comma would split a word, so it becomes a space. */
function joinList(list: string[]): string {
  return list.map((word) => word.replace(/,/g, " ").trim()).filter(Boolean).join(",");
}

export function clampSimilarity(value: number): number {
  if (!Number.isFinite(value)) return DEFAULT_SIMILARITY;
  return Math.round(Math.min(Math.max(value, MIN_SIMILARITY), MAX_SIMILARITY) * 20) / 20;
}

export function fromSearchParams(params: URLSearchParams): SearchParamsState {
  const maxPrice = nonNegative(params.get("max"));
  const shopsRaw = params.get("shops");
  const shopIds = shopsRaw
    ? shopsRaw.split(",").map((part) => positiveInt(part.trim())).filter((id): id is number => id !== undefined)
    : [];
  const sim = params.get("sim");
  return {
    q: cleanQuery(params.get("q") ?? ""),
    maxPrice,
    minPrice: nonNegative(params.get("min")),
    includeBrands: listOf(params.get("inc"), 5),
    excludeBrands: listOf(params.get("exc"), 5),
    mustHave: listOf(params.get("must"), 6),
    label: cleanQuery(params.get("label") ?? "").slice(0, 200) || undefined,
    ai: params.get("ai") === "1",
    categoryId: positiveInt(params.get("cat")),
    shopIds: shopIds.length > 0 ? [...new Set(shopIds)] : null,
    match: params.get("match") === "exact" ? "exact" : "similar",
    minSimilarity: sim === null ? DEFAULT_SIMILARITY : clampSimilarity(Number(sim)),
    mode: params.get("mode") === "existing" ? "existing" : "new",
    id: positiveInt(params.get("id")) ?? null,
    hasFilters: FILTER_KEYS.some((key) => params.has(key)),
  };
}

type FormLike = Pick<SearchParamsState, "q" | "maxPrice" | "categoryId" | "match" | "minSimilarity" | "mode"> &
  Partial<Pick<SearchParamsState, "minPrice" | "includeBrands" | "excludeBrands" | "mustHave" | "label" | "ai">> & {
  shopIds: number[] | null;
  id?: number | null;
};

export function toSearchParams(form: FormLike): URLSearchParams {
  const params = new URLSearchParams();
  params.set("q", cleanQuery(form.q));
  if (form.maxPrice !== undefined) params.set("max", String(form.maxPrice));
  if (form.minPrice !== undefined) params.set("min", String(form.minPrice));
  if (form.categoryId !== undefined) params.set("cat", String(form.categoryId));
  if (form.shopIds && form.shopIds.length > 0) params.set("shops", [...form.shopIds].sort((a, b) => a - b).join(","));
  params.set("match", form.match);
  if (form.match === "similar") params.set("sim", String(clampSimilarity(form.minSimilarity)));
  params.set("mode", form.mode);
  for (const [key, list] of [["inc", form.includeBrands], ["exc", form.excludeBrands], ["must", form.mustHave]] as const) {
    const joined = joinList(list ?? []);
    if (joined) params.set(key, joined);
  }
  const label = cleanQuery(form.label ?? "");
  if (label) params.set("label", label.slice(0, 200));
  if (label && form.ai) params.set("ai", "1");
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
  if (form.minPrice !== undefined) request.min_price = String(form.minPrice);
  if (form.includeBrands && form.includeBrands.length > 0) request.include_brands = form.includeBrands;
  if (form.excludeBrands && form.excludeBrands.length > 0) request.exclude_brands = form.excludeBrands;
  if (form.mustHave && form.mustHave.length > 0) request.must_have = form.mustHave;
  if (form.label) request.label = cleanQuery(form.label).slice(0, 200);
  if (form.categoryId !== undefined) request.category_id = form.categoryId;
  if (form.shopIds && form.shopIds.length > 0) request.shop_ids = [...form.shopIds].sort((a, b) => a - b);
  if (form.match === "similar") request.min_similarity = clampSimilarity(form.minSimilarity);
  return request;
}

/** A stable text for a request: the key of the one POST of a submit. */
export function requestKey(request: SearchRequest): string {
  return JSON.stringify(request);
}

/**
 * The same search with another amount ("Show them"): the constraints the
 * server says it applied, so a search opened from the history (a link with
 * only words and an id) keeps its category, brands and shops.
 */
export function searchWithAmount(
  page: Pick<SearchPage, "query" | "filters">,
  amount: number,
  minSimilarity?: number,
): SearchParamsState {
  const { filters } = page;
  return {
    q: cleanQuery(page.query ?? ""),
    maxPrice: amount,
    minPrice: filters.min_price != null ? Number(filters.min_price) : undefined,
    categoryId: filters.category_id ?? undefined,
    shopIds: filters.shop_ids.length > 0 ? filters.shop_ids : null,
    match: filters.match,
    minSimilarity: minSimilarity ?? filters.min_similarity,
    mode: filters.mode,
    includeBrands: filters.include_brands ?? [],
    excludeBrands: filters.exclude_brands ?? [],
    mustHave: filters.must_have ?? [],
    ai: false,
    id: null,
    hasFilters: true,
  };
}
