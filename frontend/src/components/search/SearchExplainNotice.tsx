"use client";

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

/** The next, looser "How close" for the broader rerun: 0.5, or 0.4 when already 0.5; null when already looser. */
export function broaderSimilarity(current: number): number | null {
  if (current > 0.5) return 0.5;
  if (current > 0.4) return 0.4;
  return null;
}

/** "90 read · 4 shown · 4 match but cost more · 79 not close enough to “gaming laptop”", zero parts left out. */
export function breakdownLine(explain: SearchExplain, query: string | null | undefined): string | null {
  const read = explain.read_count;
  if (read == null || read <= 0) return null;
  const text = query?.trim();
  const parts = [`${read} read`, `${explain.shown_count ?? 0} shown`];
  if (explain.above_cap_count > 0) parts.push(`${explain.above_cap_count} match but cost more`);
  if (explain.not_close_enough_count > 0) {
    parts.push(`${explain.not_close_enough_count} not close enough${text ? ` to \u201c${text}\u201d` : ""}`);
  }
  if ((explain.other_category_count ?? 0) > 0) parts.push(`${explain.other_category_count} other category`);
  if (explain.excluded_by_filters_count > 0) parts.push(`${explain.excluded_by_filters_count} filtered out`);
  if (explain.hidden_by_verdict_count > 0) parts.push(`${explain.hidden_by_verdict_count} hidden by the verdict filter`);
  return parts.join(" \u00b7 ");
}

const BUTTON =
  "inline-flex min-h-10 shrink-0 items-center justify-center rounded-md bg-primary px-5 text-small font-semibold text-on-primary transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:cursor-not-allowed disabled:opacity-60";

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
  query,
  minSimilarity,
  onBroaden,
  busy = false,
  showMissing = true,
}: {
  explain: SearchExplain | null | undefined;
  total: number;
  /** The price cap used (max_price_used), or null for none. */
  cap: string | null;
  onShowAboveCap?: (amount: number) => void;
  /** The words searched, named in the "not close enough" part. */
  query?: string | null;
  /** The "How close" used (null when the search is not by closeness). */
  minSimilarity?: number | null;
  /** Reruns the same search with a looser "How close". */
  onBroaden?: (similarity: number) => void;
  busy?: boolean;
  /** False when nothing was found at all: the empty state already says so. */
  showMissing?: boolean;
}) {
  if (!explain) return null;
  const missing = explain.missing_words;
  const above = explain.above_cap_count;
  const line = breakdownLine(explain, query);
  if ((!showMissing || missing.length === 0) && above === 0 && !line) return null;
  const broader = minSimilarity != null && explain.not_close_enough_count > 0 ? broaderSimilarity(minSimilarity) : null;

  const capText = cap !== null ? formatDt(cap) : null;
  const raised = raisedAmount(explain);

  return (
    <section aria-label="Why these results" className="flex flex-col gap-2 rounded-lg border border-line bg-selected px-4 py-3 text-small text-ink-secondary">
      {line ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p data-testid="search-breakdown">{line}</p>
          {onBroaden && broader !== null ? (
            <button type="button" disabled={busy} onClick={() => onBroaden(broader)} className={BUTTON}>
              Show broader matches
            </button>
          ) : null}
        </div>
      ) : null}
      {showMissing && missing.length > 0 ? (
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
            <button
              type="button"
              disabled={busy}
              onClick={() => onShowAboveCap(raised)}
              className={BUTTON}
            >
              Show them
            </button>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
