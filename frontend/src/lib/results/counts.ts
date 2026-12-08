import type { ProductVerdictCounts } from "@/lib/api/products";
import type { ProductVerdict, VerdictFilter } from "@/types/products";

export const EMPTY_COUNTS: ProductVerdictCounts = { fits: 0, stretch: 0, over: 0, "no-verdict": 0 };

/** Counts of one page of items (used only while the counts query loads). */
export function countVerdicts(items: { verdict: ProductVerdict | null }[]): ProductVerdictCounts {
  const counts = { ...EMPTY_COUNTS };
  for (const { verdict } of items) {
    if (verdict === "in_budget") counts.fits += 1;
    else if (verdict === "stretch") counts.stretch += 1;
    else if (verdict === "over_budget") counts.over += 1;
    else counts["no-verdict"] += 1;
  }
  return counts;
}

/** Every product of the results, whatever filter is selected. */
export function totalCount(counts: ProductVerdictCounts): number {
  return counts.fits + counts.stretch + counts.over + counts["no-verdict"];
}

/** The number shown on a filter tab: "All" is the sum, never the current filter's total. */
export function filterCount(filter: VerdictFilter, counts: ProductVerdictCounts): number {
  return filter === "all" ? totalCount(counts) : counts[filter];
}
