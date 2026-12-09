import { api } from "@/lib/api/client";
import { isApiError, networkError, toApiError } from "@/lib/api/errors";
import type { ProductVerdict } from "@/types/products";
import type {
  SearchHistoryDetail,
  SearchHistoryPage,
  SearchPage,
  SearchRequest,
  UnderstandRead,
} from "@/types/search";

export interface SearchPageParams {
  page: number;
  page_size: number;
  verdict?: ProductVerdict[];
}

export const searchQueryKeys = {
  /** One POST per submit (the key is the serialized request): it also adds a row to the history. */
  run: (key: string) => ["search", "run", key] as const,
  /** Paging and filtering a search that already exists (no new history row). */
  page: (searchId: number, params: SearchPageParams) => ["search", "page", searchId, params] as const,
  history: ["search-history"] as const,
  historyList: (page: number, pageSize: number) => ["search-history", "list", page, pageSize] as const,
  historyDetail: (searchId: number) => ["search-history", "detail", searchId] as const,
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

async function callNoContent(
  request: () => Promise<{ error?: unknown; response: Response }>,
): Promise<void> {
  try {
    const { error, response } = await request();
    if (error || !response.ok) throw toApiError(error, response.status);
  } catch (error) {
    if (isApiError(error)) throw error;
    throw networkError();
  }
}

/** Runs a new search and saves it in the history. */
export function runSearch(body: SearchRequest): Promise<SearchPage> {
  return call(() => api.POST("/api/v1/search", { body }));
}

/** Reads a sentence into constraints (text, category, prices, brands, specs). Saves nothing. */
export function understandSearch(text: string): Promise<UnderstandRead> {
  return call(() => api.POST("/api/v1/search/understand", { body: { text } }));
}

/** Another page or filter of a saved search, run again on today's catalog. */
export function getSearchPage(searchId: number, params: SearchPageParams): Promise<SearchPage> {
  return call(() =>
    api.GET("/api/v1/search/{search_id}", {
      params: { path: { search_id: searchId }, query: params },
    }),
  );
}

export function getSearchHistory(page: number, pageSize: number): Promise<SearchHistoryPage> {
  return call(() =>
    api.GET("/api/v1/search-history", { params: { query: { page, page_size: pageSize } } }),
  );
}

export function getSearchHistoryDetail(searchId: number): Promise<SearchHistoryDetail> {
  return call(() =>
    api.GET("/api/v1/search-history/{search_id}", {
      params: { path: { search_id: searchId } },
    }),
  );
}

export function deleteSearch(searchId: number): Promise<void> {
  return callNoContent(() =>
    api.DELETE("/api/v1/search-history/{search_id}", {
      params: { path: { search_id: searchId } },
    }),
  );
}

export function clearSearchHistory(): Promise<void> {
  return callNoContent(() => api.DELETE("/api/v1/search-history"));
}
