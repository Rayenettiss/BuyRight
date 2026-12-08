import type { ProductSortOrder, VerdictFilter, VerdictStatus } from "@/types/products";
import { VERDICT_LABELS } from "@/components/products/VerdictBadge";
import { filterCount } from "@/lib/results/counts";

interface ResultsToolbarProps {
  filter: VerdictFilter;
  sortOrder: ProductSortOrder;
  counts: Record<VerdictStatus | "no-verdict", number>;
  resultCount: number;
  onFilterChange: (filter: VerdictFilter) => void;
  onSortChange: (sortOrder: ProductSortOrder) => void;
}

const FILTERS: { value: VerdictFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "fits", label: VERDICT_LABELS.fits },
  { value: "stretch", label: VERDICT_LABELS.stretch },
  { value: "over", label: VERDICT_LABELS.over },
  { value: "no-verdict", label: "No verdict" },
];

export function ResultsToolbar({
  filter,
  sortOrder,
  counts,
  resultCount,
  onFilterChange,
  onSortChange,
}: ResultsToolbarProps) {
  return (
    <section
      aria-label="Filters and sorting"
      className="flex flex-col gap-5 rounded-lg border border-line bg-surface p-4 sm:p-5"
    >
      <div className="flex flex-col gap-3">
        <h2 className="text-label uppercase text-muted">Filter by verdict</h2>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Filter by verdict">
          {FILTERS.map((option) => {
            const count = filterCount(option.value, counts);
            const selected = filter === option.value;

            return (
              <button
                key={option.value}
                type="button"
                aria-pressed={selected}
                onClick={() => onFilterChange(option.value)}
                className={`inline-flex min-h-10 items-center gap-2 rounded-pill border px-4 text-small font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus ${
                  selected
                    ? "border-primary bg-primary text-on-primary"
                    : "border-line bg-surface text-ink hover:bg-selected"
                }`}
              >
                <span>{option.label}</span>
                <span className={selected ? "opacity-80" : "text-muted"}>{count}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <p aria-live="polite" className="text-small text-muted">
          {resultCount} {resultCount === 1 ? "result" : "results"}
        </p>
        <label className="flex items-center gap-3 text-small font-semibold text-ink" htmlFor="results-sort">
          Sort by
          <select
            id="results-sort"
            value={sortOrder}
            onChange={(event) => onSortChange(event.target.value as ProductSortOrder)}
            className="min-h-11 rounded-md border border-line bg-surface px-3 text-small font-normal text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
          >
            <option value="default">BuyRight verdict</option>
            <option value="price-ascending">Price: low to high</option>
            <option value="price-descending">Price: high to low</option>
            <option value="name-ascending">Name: A to Z (current page)</option>
          </select>
        </label>
      </div>
    </section>
  );
}
