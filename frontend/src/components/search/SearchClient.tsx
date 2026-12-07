"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent, type ReactNode } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";

import { PageContainer, PageHeader, SECONDARY_LINK } from "@/components/app/PageContainer";
import { ProductCard } from "@/components/products/ProductCard";
import { VERDICT_LABELS } from "@/components/products/VerdictBadge";
import { RecentSearches } from "@/components/search/RecentSearches";
import { Button } from "@/components/ui/Button";
import { CameraIcon, SearchIcon } from "@/components/ui/icons";
import { isApiError } from "@/lib/api/errors";
import { getSearchPage, runSearch, searchQueryKeys, type SearchPageParams } from "@/lib/api/search";
import { toApiVerdict, VERDICT_STATUSES, type VerdictStatus } from "@/types/products";

const PAGE_SIZE = 20;
const POPULAR_SEARCHES = ["Laptops", "Phones", "Headphones", "Monitors", "Office chairs"];

type Filter = VerdictStatus | "all";

function searchHref(q: string, id?: number): string {
  const query = `/search?q=${encodeURIComponent(q)}`;
  return id ? `${query}&id=${id}` : query;
}

// ── Search box ───────────────────────────────────────────────────────

function SearchForm({ current }: { current: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [text, setText] = useState(current);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const q = text.trim().replace(/\s+/g, " ");
    if (!q) return;
    // Submitting always runs a new search (a new row in the history),
    // even with the same words as the one on screen.
    queryClient.removeQueries({ queryKey: searchQueryKeys.run(q) });
    router.push(searchHref(q));
  }

  return (
    <section className="rounded-lg border border-line bg-surface p-5 shadow-card md:p-6">
      <h2 className="font-display text-heading-3 text-ink">What are you looking for?</h2>
      <p className="mt-1 text-small text-muted">
        Describe it in your own words, with a price if you like: &ldquo;laptop for programming under 2000 DT&rdquo;.
      </p>
      <div className="mt-4 flex flex-col gap-3 lg:flex-row">
        <form role="search" onSubmit={submit} className="flex min-w-0 flex-1 flex-col gap-3 sm:flex-row">
          <label htmlFor="search-page-input" className="sr-only">
            Search products
          </label>
          <div className="relative min-w-0 flex-1">
            <SearchIcon className="pointer-events-none absolute left-4 top-1/2 size-5 -translate-y-1/2 text-muted" />
            <input
              id="search-page-input"
              type="search"
              value={text}
              onChange={(event) => setText(event.target.value)}
              maxLength={500}
              placeholder="e.g. Laptop for programming under 2,000 DT"
              className="h-12 w-full rounded-md border border-line bg-page pl-12 pr-4 text-body text-ink placeholder:text-muted focus:border-focus focus:bg-surface focus:outline-none"
            />
          </div>
          <Button type="submit" className="sm:w-36" disabled={!text.trim()}>
            Search
          </Button>
        </form>
        <div
          aria-disabled="true"
          title="Search by photo is coming soon"
          className="flex h-12 shrink-0 items-center gap-3 rounded-md border border-dashed border-line bg-page px-4 text-ink-secondary lg:w-56"
        >
          <CameraIcon className="size-5" />
          <span className="flex flex-col leading-tight">
            <span className="text-small font-semibold">Search by photo</span>
            <span className="text-small text-muted">Coming soon</span>
          </span>
        </div>
      </div>
    </section>
  );
}

// ── States ───────────────────────────────────────────────────────────

function LoadingGrid() {
  return (
    <div aria-label="Searching" aria-busy="true" className="grid gap-5 sm:grid-cols-2">
      {Array.from({ length: 4 }, (_, index) => (
        <div key={index} className="overflow-hidden rounded-lg border border-line bg-surface">
          <div className="aspect-[2/1] animate-pulse bg-card" />
          <div className="space-y-4 p-5">
            <div className="h-4 w-1/3 animate-pulse rounded-sm bg-card" />
            <div className="h-6 w-4/5 animate-pulse rounded-sm bg-card" />
          </div>
        </div>
      ))}
    </div>
  );
}

function MessageState({ title, message, children }: { title: string; message: string; children?: ReactNode }) {
  return (
    <section className="rounded-lg border border-line bg-surface px-6 py-12 text-center">
      <h2 className="font-display text-heading-3 text-ink">{title}</h2>
      <p className="mx-auto mt-2 max-w-lg text-body text-muted">{message}</p>
      {children ? <div className="mx-auto mt-6 flex max-w-xs justify-center">{children}</div> : null}
    </section>
  );
}

// ── Results ──────────────────────────────────────────────────────────

/**
 * Results of one search. A typed query (?q=) is POSTed once, which also saves
 * it in the history; the URL then gets its id (?q=...&id=12). Everything
 * after that (other pages, verdict filters, a refresh, the back button, a
 * search opened again from the history) uses GET /search/{id}, which adds no
 * history row.
 */
function SearchResults({ q, rerunId }: { q: string; rerunId: number | null }) {
  const queryClient = useQueryClient();
  const router = useRouter();
  const [page, setPage] = useState(1);
  const [filter, setFilter] = useState<Filter>("all");

  const runQuery = useQuery({
    queryKey: searchQueryKeys.run(q),
    queryFn: async () => {
      const result = await runSearch({ q, sort: "verdict", page: 1, page_size: PAGE_SIZE });
      void queryClient.invalidateQueries({ queryKey: searchQueryKeys.history });
      // Page 1 is already known: the GET below starts from it, then the URL
      // gets the id so a refresh does not save the search a second time.
      queryClient.setQueryData(
        searchQueryKeys.page(result.search_id, { page: 1, page_size: PAGE_SIZE }),
        result,
      );
      router.replace(searchHref(q, result.search_id), { scroll: false });
      return result;
    },
    enabled: Boolean(q) && rerunId === null,
    // Never re-POST by itself: each POST is a new row in the history.
    staleTime: Infinity,
    gcTime: 30 * 60_000,
    retry: false,
  });

  const searchId = rerunId ?? runQuery.data?.search_id ?? null;
  const usesPageQuery = rerunId !== null || page > 1 || filter !== "all";
  const params: SearchPageParams = {
    page,
    page_size: PAGE_SIZE,
    ...(filter === "all" ? {} : { verdict: [toApiVerdict(filter)] }),
  };
  const pageQuery = useQuery({
    queryKey: searchQueryKeys.page(searchId ?? 0, params),
    queryFn: () => getSearchPage(searchId!, params),
    enabled: usesPageQuery && searchId !== null,
    placeholderData: keepPreviousData,
  });

  const active = usesPageQuery ? pageQuery : runQuery;
  const data = active.data;
  const pageCount = data ? Math.ceil(data.total / PAGE_SIZE) : 0;
  const shownQuery = data?.query ?? q;

  function changeFilter(next: Filter) {
    setFilter(next);
    setPage(1);
  }

  if (active.isError) {
    const notFound = isApiError(active.error) && active.error.status === 404;
    return (
      <MessageState
        title={notFound ? "Search not found" : "We couldn’t run this search"}
        message={
          notFound
            ? "This search is no longer in your history. Start a new one above."
            : "Search is not available right now. Try again in a moment."
        }
      >
        {notFound ? (
          <Link href="/search" className={SECONDARY_LINK}>
            New search
          </Link>
        ) : (
          <Button className="max-w-xs" onClick={() => void active.refetch()}>
            Try again
          </Button>
        )}
      </MessageState>
    );
  }

  if (!data) return <LoadingGrid />;

  return (
    <section aria-labelledby="search-results-title" className="flex flex-col gap-5">
      <div className="flex flex-col gap-2">
        <h2 id="search-results-title" className="font-display text-heading-2 text-ink">
          {shownQuery ? <>Results for &ldquo;{shownQuery}&rdquo;</> : "Results"}
        </h2>
        {data.parsed.understood.length > 0 ? (
          <ul aria-label="What we understood" className="flex flex-wrap gap-2">
            {data.parsed.understood.map((item) => (
              <li key={item} className="rounded-pill bg-selected px-3 py-1 text-small font-semibold text-ink-secondary">
                {item}
              </li>
            ))}
          </ul>
        ) : null}
      </div>

      {data.has_budget ? (
        <div role="group" aria-label="Filter by verdict" className="flex flex-wrap gap-2">
          {(["all", ...VERDICT_STATUSES] as Filter[]).map((value) => {
            const selected = filter === value;
            return (
              <button
                key={value}
                type="button"
                aria-pressed={selected}
                onClick={() => changeFilter(value)}
                className={`min-h-9 rounded-pill border px-4 text-small font-semibold transition-colors ${
                  selected ? "border-ink bg-selected text-ink" : "border-line bg-surface text-ink-secondary hover:bg-page"
                }`}
              >
                {value === "all" ? "All results" : VERDICT_LABELS[value]}
              </button>
            );
          })}
        </div>
      ) : null}

      <p aria-live="polite" className="text-small text-muted">
        {data.total} {data.total === 1 ? "result" : "results"} · best fit first
        {active.isFetching ? " · updating…" : ""}
      </p>

      {data.items.length === 0 ? (
        <MessageState
          title={filter === "all" ? "No product matches" : "No product for this verdict"}
          message={
            filter === "all"
              ? "Try other words, a higher price, or check that your shops are selected."
              : "Try another filter to see more results."
          }
        />
      ) : (
        <div className="grid gap-5 sm:grid-cols-2">
          {data.items.map((product) => (
            <ProductCard key={product.id} product={product} showVerdict={data.has_budget} />
          ))}
        </div>
      )}

      {pageCount > 1 ? (
        <nav aria-label="Result pages" className="flex flex-col items-center gap-3 sm:flex-row sm:justify-center">
          <Button className="w-full sm:w-36" disabled={page <= 1} onClick={() => setPage((current) => current - 1)}>
            Previous
          </Button>
          <p className="text-small text-muted">
            Page {page} of {pageCount}
          </p>
          <Button
            className="w-full sm:w-36"
            disabled={page >= pageCount}
            onClick={() => setPage((current) => current + 1)}
          >
            Next
          </Button>
        </nav>
      ) : null}
    </section>
  );
}

// ── Landing (no search yet) ──────────────────────────────────────────

function PopularSearches() {
  return (
    <section aria-labelledby="popular-searches" className="flex flex-col gap-2">
      <h2 id="popular-searches" className="font-display text-heading-3 text-ink">
        Popular searches
      </h2>
      <p className="text-small text-muted">Try a suggested category</p>
      <ul className="mt-1 flex flex-wrap gap-2">
        {POPULAR_SEARCHES.map((label) => (
          <li key={label}>
            <Link
              href={searchHref(label)}
              className="inline-flex min-h-9 items-center rounded-pill border border-line bg-surface px-5 text-small font-semibold text-ink-secondary transition-colors hover:bg-page"
            >
              {label}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

const TIPS = [
  { title: "Specify your needs", text: "Example: under 1,500 DT" },
  { title: "Tell us how you'll use it", text: "Example: for programming" },
  { title: "Name the brand if you have one", text: "Example: Lenovo laptop" },
];

function SearchTips() {
  return (
    <section aria-labelledby="search-tips" className="rounded-lg border border-line bg-surface p-5 shadow-card">
      <h2 id="search-tips" className="font-display text-heading-3 text-ink">
        Get better matches
      </h2>
      <p className="mt-1 text-small text-muted">A few details help BuyRight find the right product.</p>
      <ol className="mt-4 divide-y divide-line">
        {TIPS.map((tip, index) => (
          <li key={tip.title} className="flex gap-3 py-3">
            <span className="flex size-9 shrink-0 items-center justify-center rounded-md bg-selected text-small font-semibold text-ink">
              {String(index + 1).padStart(2, "0")}
            </span>
            <span className="flex flex-col">
              <span className="text-body font-semibold text-ink">{tip.title}</span>
              <span className="text-small text-muted">{tip.text}</span>
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}

// ── Page ─────────────────────────────────────────────────────────────

export function SearchClient() {
  const searchParams = useSearchParams();
  const q = (searchParams.get("q") ?? "").trim().replace(/\s+/g, " ");
  const rawId = searchParams.get("id");
  const parsedId = rawId && /^\d+$/.test(rawId) ? Number(rawId) : null;
  const rerunId = parsedId && parsedId > 0 ? parsedId : null;
  const hasSearch = Boolean(q) || rerunId !== null;

  return (
    <PageContainer>
      <PageHeader
        title="Search"
        description="Search by description to find the right product in your shops."
        actions={
          <Link href="/search/history" className={SECONDARY_LINK}>
            Search history
          </Link>
        }
      />

      <SearchForm key={q} current={q} />

      {hasSearch ? (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
          <SearchResults key={q || `id-${rerunId}`} q={q} rerunId={rerunId} />
          <aside className="flex flex-col gap-6">
            <RecentSearches compact />
          </aside>
        </div>
      ) : (
        <>
          <PopularSearches />
          <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
            <RecentSearches />
            <SearchTips />
          </div>
        </>
      )}
    </PageContainer>
  );
}
