import type { components } from "@/types/api";

/** POST /api/v1/search and GET /api/v1/search/{id} (M6-04). */
export type SearchRequest = components["schemas"]["SearchRequest"];
export type SearchPage = components["schemas"]["SearchPage"];
export type LiveScanRead = components["schemas"]["LiveScanRead"];
export type SearchFiltersRead = components["schemas"]["SearchFiltersRead"];
export type MatchMode = components["schemas"]["MatchMode"];
/** "new" reads the shops now; "existing" searches the products already found. */
export type SearchMode = components["schemas"]["SearchMode"];
/** POST /api/v1/search/understand (M7-08). */
export type UnderstandRead = components["schemas"]["UnderstandRead"];
export type ConstraintChip = components["schemas"]["ConstraintChip"];
export type ParsedQuery = components["schemas"]["ParsedQueryRead"];

/** GET /api/v1/search-history and GET /api/v1/search-history/{id} (M6-05). */
export type SearchHistoryItem = components["schemas"]["SearchHistoryItem"];
export type SearchHistoryPage = components["schemas"]["SearchHistoryPage"];
export type SearchHistoryDetail = components["schemas"]["SearchHistoryDetail"];
export type SearchResultItem = components["schemas"]["SearchResultItem"];

/** Why a search has few results or not what was asked (rules, no AI). */
export type SearchExplain = components["schemas"]["SearchExplainRead"];
