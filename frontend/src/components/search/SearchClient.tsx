"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";

import { PageContainer, PageHeader, SECONDARY_LINK } from "@/components/app/PageContainer";
import { ProductCard } from "@/components/products/ProductCard";
import { VERDICT_LABELS } from "@/components/products/VerdictBadge";
import { LiveSearchStatus, isLiveActive } from "@/components/search/LiveSearchStatus";
import { RecentSearches } from "@/components/search/RecentSearches";
import { SearchExplainNotice } from "@/components/search/SearchExplainNotice";
import { SearchForm } from "@/components/search/SearchForm";
import { UnderstoodChips } from "@/components/search/UnderstoodChips";
import { Button } from "@/components/ui/Button";
import { isApiError } from "@/lib/api/errors";
import { getSearchPage, runSearch, searchQueryKeys, type SearchPageParams } from "@/lib/api/search";
import { SHOPS_KEY, getSupportedShops } from "@/lib/api/shops";
import { formatDt } from "@/lib/budget/format";
import { useJobStream } from "@/lib/scan/useJobStream";
import {
  PAGE_SIZE,
  fromSearchParams,
  requestKey,
  searchWithAmount,
  toRequest,
  toSearchParams,
  type SearchParamsState,
} from "@/lib/search/params";
import { toApiVerdict, VERDICT_STATUSES, type VerdictStatus } from "@/types/products";
import type { SearchPage } from "@/types/search";

const POPULAR_SEARCHES = ["Laptops", "Phones", "Headphones", "Monitors", "Office chairs"];
const REFETCH_EVERY_MS = 3000;
const NEW_BADGE_MS = 5000;
const ENDED_JOB = new Set(["completed", "partial", "failed"]);

type Filter = VerdictStatus | "all";

function searchHref(q: string, id?: number): string {
  const query = `/search?q=${encodeURIComponent(q)}`;
  return id ? `${query}&id=${id}` : query;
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

function SkeletonSlots({ count }: { count: number }) {
  return (
    <div aria-hidden="true" className="grid gap-5 sm:grid-cols-2">
      {Array.from({ length: count }, (_, index) => (
        <div key={index} className="overflow-hidden rounded-lg border border-line bg-surface">
          <div className="aspect-[2/1] animate-pulse bg-card motion-reduce:animate-none" />
          <div className="space-y-3 p-5">
            <div className="h-4 w-1/3 animate-pulse rounded-sm bg-card motion-reduce:animate-none" />
            <div className="h-6 w-4/5 animate-pulse rounded-sm bg-card motion-reduce:animate-none" />
            <div className="h-7 w-2/5 animate-pulse rounded-sm bg-card motion-reduce:animate-none" />
          </div>
        </div>
      ))}
    </div>
  );
}

/** "Up to 2 184 DT: what you can spend now": the price cap this search used. */
function priceCapLine(data: SearchPage): string | null {
  const { max_price_used: used, max_price_source: source } = data.filters;
  if (source === "none" || used === null) return source === "none" ? "No price limit." : null;
  const amount = formatDt(used);
  return source === "spendable_now" ? `Up to ${amount}: what you can spend now.` : `Up to ${amount}: the amount you chose.`;
}

function errorMessage(error: unknown): { title: string; message: string } {
  if (isApiError(error) && error.status === 404) {
    return { title: "Search not found", message: "This search is no longer in your history. Start a new one above." };
  }
  if (isApiError(error) && error.code === "NO_SHOP_SELECTED") {
    return { title: "Pick a shop", message: "Tick at least one shop in the filters, then search again." };
  }
  if (isApiError(error) && error.code === "INVALID_SHOP_IDS") {
    return { title: "A shop is not available", message: "One of the selected shops cannot be searched. Change the shops and search again." };
  }
  return { title: "We couldn’t run this search", message: "Search is not available right now. Try again in a moment." };
}

/**
 * Results of one search. A search from the form (?q=&max=&mode=...) is POSTed
 * once, which also saves it in the history; the URL then gets its id
 * (...&id=12). Everything after that (other pages, verdict filters, a refresh,
 * the back button, a search opened again from the history) uses GET
 * /search/{id}, which adds no history row and never starts a scan.
 *
 * When the POST starts a live scan, the page follows its job: shop progress,
 * and the results are fetched again (at most every 3 s) as products arrive.
 */
function SearchResults({ state, shopNames }: { state: SearchParamsState; shopNames: Map<number, string> }) {
  const queryClient = useQueryClient();
  const router = useRouter();
  const [page, setPage] = useState(1);
  const [filter, setFilter] = useState<Filter>("all");
  const [followed, setFollowed] = useState<number | null>(null);

  const rerunId = state.id;
  const request = useMemo(() => toRequest(state), [state]);
  const runKey = requestKey(request);

  const runQuery = useQuery({
    queryKey: searchQueryKeys.run(runKey),
    queryFn: async () => {
      const result = await runSearch(request);
      void queryClient.invalidateQueries({ queryKey: searchQueryKeys.history });
      // Page 1 is already known: the GET below starts from it, then the URL
      // gets the id so a refresh does not save the search a second time.
      queryClient.setQueryData(
        searchQueryKeys.page(result.search_id, { page: 1, page_size: PAGE_SIZE }),
        result,
      );
      router.replace(`/search?${toSearchParams({ ...state, id: result.search_id }).toString()}`, { scroll: false });
      return result;
    },
    enabled: Boolean(state.q) && rerunId === null,
    // Never re-POST by itself: each POST is a new row in the history.
    staleTime: Infinity,
    gcTime: 30 * 60_000,
    retry: false,
  });

  const searchId = rerunId ?? runQuery.data?.search_id ?? null;
  const usesPageQuery = rerunId !== null || page > 1 || filter !== "all" || followed !== null;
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

  // Follow the job the search started (or one already running).
  const liveJobId = data?.live?.job_id ?? null;
  if (liveJobId !== null && followed !== liveJobId && isLiveActive(data?.live)) setFollowed(liveJobId);
  const stream = useJobStream(followed);
  const jobStatus = stream.job?.status ?? null;
  const jobEnded = jobStatus !== null && ENDED_JOB.has(jobStatus);
  const scanning = followed !== null && !jobEnded && isLiveActive(data?.live) && !stream.error;
  const { refetch } = pageQuery;

  // Fetch the results again when products arrive, at most once every 3 s.
  const arrivedCount = stream.products.length;
  const lastFetch = useRef(0);
  useEffect(() => {
    if (followed === null || arrivedCount === 0 || searchId === null) return;
    const wait = Math.max(REFETCH_EVERY_MS - (Date.now() - lastFetch.current), 0);
    const timer = setTimeout(() => {
      lastFetch.current = Date.now();
      void refetch();
    }, wait);
    return () => clearTimeout(timer);
  }, [followed, arrivedCount, searchId, refetch]);

  // The job ended: one last fetch, and the history shows the final count.
  const finalFetched = useRef<number | null>(null);
  useEffect(() => {
    if (followed === null || !jobEnded || finalFetched.current === followed) return;
    finalFetched.current = followed;
    void refetch();
    void queryClient.invalidateQueries({ queryKey: searchQueryKeys.history });
  }, [followed, jobEnded, refetch, queryClient]);

  // Re-render every second while products arrive so "New" badges expire.
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (arrivedCount === 0) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [arrivedCount]);
  const arrivals = useMemo(() => new Map(stream.products.map((p) => [p.product_id, p.receivedAt])), [stream.products]);

  const pageCount = data ? Math.ceil(data.total / PAGE_SIZE) : 0;
  const shownQuery = state.label ?? data?.query ?? state.q;
  const understood =
    Boolean(state.label) &&
    (state.categoryId !== undefined ||
      state.minPrice !== undefined ||
      state.maxPrice !== undefined ||
      state.includeBrands.length + state.excludeBrands.length + state.mustHave.length > 0);
  const isNewMode = (data?.filters.mode ?? state.mode) === "new";

  function changeFilter(next: Filter) {
    setFilter(next);
    setPage(1);
  }

  if (active.isError && !data) {
    const { title, message } = errorMessage(active.error);
    const notFound = isApiError(active.error) && active.error.status === 404;
    const retryable = !isApiError(active.error) || (active.error.code !== "NO_SHOP_SELECTED" && active.error.code !== "INVALID_SHOP_IDS");
    return (
      <MessageState title={title} message={message}>
        {notFound ? (
          <Link href="/search" className={SECONDARY_LINK}>
            New search
          </Link>
        ) : retryable ? (
          <Button className="max-w-xs" onClick={() => void active.refetch()}>
            Try again
          </Button>
        ) : null}
      </MessageState>
    );
  }

  if (!data) return <LoadingGrid />;

  const capLine = priceCapLine(data);

  return (
    <section aria-labelledby="search-results-title" className="flex min-w-0 flex-col gap-5">
      <div className="flex flex-col gap-2">
        <h2 id="search-results-title" className="font-display text-heading-2 text-ink">
          {shownQuery ? <>Results for &ldquo;{shownQuery}&rdquo;</> : "Results"}
        </h2>
        {capLine ? <p className="text-small font-semibold text-ink-secondary">{capLine}</p> : null}
        {understood ? (
          <UnderstoodChips
            state={state}
            onChange={(next) => router.push(`/search?${toSearchParams({ ...next, id: null }).toString()}`)}
          />
        ) : data.parsed.understood.length > 0 ? (
          <ul aria-label="What we understood" className="flex flex-wrap gap-2">
            {data.parsed.understood.map((item) => (
              <li key={item} className="rounded-pill bg-selected px-3 py-1 text-small font-semibold text-ink-secondary">
                {item}
              </li>
            ))}
          </ul>
        ) : null}
      </div>

      <LiveSearchStatus live={data.live} stream={stream} query={data.query ?? state.q} shopNames={shopNames} active={followed !== null} />
      {stream.error && followed !== null ? (
        <p className="text-small text-muted">Live updates paused, results refresh when you reload.</p>
      ) : null}

      {!scanning ? (
        <SearchExplainNotice
          explain={data.explain}
          total={data.total}
          showMissing={data.total > 0 || filter !== "all"}
          cap={data.filters.max_price_used}
          query={data.query ?? state.q}
          minSimilarity={data.filters.match === "similar" ? data.filters.min_similarity : null}
          onShowAboveCap={(amount) => {
            const next = searchWithAmount(data, amount);
            queryClient.removeQueries({ queryKey: searchQueryKeys.run(requestKey(toRequest(next))) });
            router.push(`/search?${toSearchParams(next).toString()}`);
          }}
          onBroaden={(similarity) => {
            const cap = data.filters.max_price_used;
            const next = searchWithAmount(data, cap != null ? Number(cap) : 0, similarity);
            if (cap == null) next.maxPrice = undefined;
            queryClient.removeQueries({ queryKey: searchQueryKeys.run(requestKey(toRequest(next))) });
            router.push(`/search?${toSearchParams(next).toString()}`);
          }}
        />
      ) : null}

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
                className={`min-h-10 rounded-pill border px-4 text-small font-semibold transition-colors ${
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
        {data.total} {data.total === 1 ? "result" : "results"} · {isNewMode ? "closest to your search first" : "best fit first"}
        {scanning || active.isFetching ? " · updating…" : ""}
      </p>

      {data.items.length === 0 ? (
        scanning ? (
          <SkeletonSlots count={4} />
        ) : (
          <MessageState
            title={filter === "all" ? "No product matches" : "No product for this verdict"}
            message={
              filter === "all"
                ? `No products found for “${shownQuery ?? ""}”. Try another shop or a higher amount.`
                : "Try another filter to see more results."
            }
          />
        )
      ) : (
        <div className="grid gap-5 sm:grid-cols-2">
          {data.items.map((product) => {
            const receivedAt = arrivals.get(product.id);
            const isNew = receivedAt !== undefined && now - receivedAt < NEW_BADGE_MS;
            return (
              <div key={product.id} className={`relative ${receivedAt !== undefined ? "live-card-in" : ""}`}>
                <ProductCard product={product} showVerdict={data.has_budget} />
                {isNew ? (
                  <span className="pointer-events-none absolute left-3 top-3 z-10 rounded-pill bg-primary px-3 py-1 text-label text-on-primary">
                    New
                  </span>
                ) : null}
              </div>
            );
          })}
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
              className="inline-flex min-h-10 items-center rounded-pill border border-line bg-surface px-5 text-small font-semibold text-ink-secondary transition-colors hover:bg-page"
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
  const queryText = searchParams.toString();
  const state = useMemo(() => fromSearchParams(new URLSearchParams(queryText)), [queryText]);
  const hasSearch = Boolean(state.q) || state.id !== null;

  const shopsQuery = useQuery({ queryKey: SHOPS_KEY, queryFn: getSupportedShops });
  const shopNames = useMemo(
    () => new Map((shopsQuery.data ?? []).map((shop) => [shop.id, shop.name] as const)),
    [shopsQuery.data],
  );

  // A search opened from the history has no filters in its link: read them
  // from the saved search (the same GET the results use, so it is fetched once).
  const needsSaved = state.id !== null && !state.hasFilters;
  const saved = useQuery({
    queryKey: searchQueryKeys.page(state.id ?? 0, { page: 1, page_size: PAGE_SIZE }),
    queryFn: () => getSearchPage(state.id!, { page: 1, page_size: PAGE_SIZE }),
    enabled: needsSaved,
  });
  const formInitial: SearchParamsState = useMemo(() => {
    if (!needsSaved || !saved.data) return state;
    const filters = saved.data.filters;
    return {
      ...state,
      q: saved.data.query ?? state.q,
      maxPrice: filters.max_price_source === "user" && filters.max_price_used !== null ? Number(filters.max_price_used) : undefined,
      shopIds: filters.shop_ids.length > 0 ? filters.shop_ids : null,
      match: filters.match,
      minSimilarity: filters.min_similarity,
      mode: filters.mode,
    };
  }, [needsSaved, saved.data, state]);
  const formKey = needsSaved ? (saved.data ? `saved-${state.id}` : `loading-${state.id}`) : toSearchParams({ ...state, id: null }).toString();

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

      <SearchForm key={formKey} initial={formInitial} />

      {hasSearch ? (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
          <SearchResults key={needsSaved ? `id-${state.id}` : formKey} state={state} shopNames={shopNames} />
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
