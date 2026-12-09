"use client";

import { Button } from "@/components/ui/Button";
import { formatDt } from "@/lib/budget/format";
import type { SearchExplain } from "@/types/search";

/** The words nobody holds, as “rtx”, “4060”. */
function quoted(words: string[]): string {
  return words.map((word) => `“${word}”`).join(", ");
}

/** The amount that lets every product above the cap in: the highest price, rounded up. */
export function raisedAmount(explain: SearchExplain): number | null {
  if (explain.above_cap_max_price == null) return null;
  const amount = Math.ceil(Number(explain.above_cap_max_price));
  return Number.isFinite(amount) ? amount : null;
}

/**
 * Why the list is short or not what was asked: the query words no result holds
 * and the matching products above the price cap. Facts come from the server
 * (rules, no AI); nothing is shown when there is nothing to explain.
 */
export function SearchExplainNotice({
  explain,
  total,
  cap,
  onShowAboveCap,
  busy = false,
}: {
  explain: SearchExplain | null | undefined;
  total: number;
  /** The price cap used (max_price_used), or null for none. */
  cap: string | null;
  onShowAboveCap?: (amount: number) => void;
  busy?: boolean;
}) {
  if (!explain) return null;
  const missing = explain.missing_words;
  const above = explain.above_cap_count;
  if (missing.length === 0 && above === 0) return null;

  const capText = cap !== null ? formatDt(cap) : null;
  const raised = raisedAmount(explain);

  return (
    <section aria-label="Why these results" className="flex flex-col gap-2 rounded-lg border border-line bg-selected px-4 py-3 text-small text-ink-secondary">
      {missing.length > 0 ? (
        <p>
          <span className="font-semibold text-ink">
            No product with {quoted(missing)} found{capText ? ` up to ${capText}` : ""}.
          </span>{" "}
          {total > 0 ? "Here are the closest matches." : null}
        </p>
      ) : null}
      {above > 0 ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p>
            {above} matching {above === 1 ? "product costs" : "products cost"} more than {capText ?? "your limit"}
            {explain.above_cap_min_price != null ? ` (from ${formatDt(explain.above_cap_min_price)})` : ""}.
          </p>
          {onShowAboveCap && raised !== null ? (
            <Button type="button" className="w-auto min-h-10 px-4" disabled={busy} onClick={() => onShowAboveCap(raised)}>
              Show them
            </Button>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
