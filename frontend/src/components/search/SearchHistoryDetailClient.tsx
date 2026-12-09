"use client";

import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { PageContainer, PageHeader, PRIMARY_LINK, SECONDARY_LINK } from "@/components/app/PageContainer";
import { formatPrice } from "@/components/products/ProductCard";
import { ProductCard } from "@/components/products/ProductCard";
import { VerdictBadge } from "@/components/products/VerdictBadge";
import { SearchExplainNotice } from "@/components/search/SearchExplainNotice";
import { Button } from "@/components/ui/Button";
import { isApiError } from "@/lib/api/errors";
import { deleteSearch, getSearchHistoryDetail, getSearchPage, searchQueryKeys } from "@/lib/api/search";
import { formatResultCount, formatSearchDate, searchAgainHref } from "@/lib/search/format";
import { PAGE_SIZE, searchWithAmount, toSearchParams } from "@/lib/search/params";
import { toVerdictStatus } from "@/types/products";
import type { SearchResultItem } from "@/types/search";

function PriceChange({ item }: { item: SearchResultItem }) {
  if (item.price === null || item.price_at_search === null) return null;
  const change = Number(item.price) - Number(item.price_at_search);
  if (!Number.isFinite(change) || change === 0) return null;
  const currency = item.currency ?? "TND";
  const cheaper = change < 0;
  return (
    <p className={`text-small font-semibold ${cheaper ? "text-signal-fits" : "text-signal-over"}`}>
      {cheaper ? "Cheaper" : "Pricier"} than when you searched (was {formatPrice(item.price_at_search, currency)})
    </p>
  );
}

function ResultRow({ item, showVerdict }: { item: SearchResultItem; showVerdict: boolean }) {
  const [imageFailed, setImageFailed] = useState(false);
  const showImage = Boolean(item.image_url) && !imageFailed;

  return (
    <li className="relative flex gap-4 rounded-lg border border-line bg-surface p-4 shadow-card transition-shadow focus-within:shadow-raised hover:shadow-raised">
      <div className="relative size-20 shrink-0 overflow-hidden rounded-md bg-card">
        {showImage ? (
          <Image
            src={item.image_url!}
            alt=""
            fill
            sizes="80px"
            unoptimized
            onError={() => setImageFailed(true)}
            className="object-contain p-2"
          />
        ) : null}
      </div>

      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <span className="text-small text-muted">
          #{item.rank}
          {item.shop_name ? ` · ${item.shop_name}` : ""}
          {item.brand ? ` · ${item.brand}` : ""}
        </span>
        <h3 className="line-clamp-2 text-body font-semibold text-ink">
          <Link
            href={`/products/${item.product_id}`}
            className="after:absolute after:inset-0 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
          >
            {item.name}
          </Link>
        </h3>
        {item.available ? (
          <PriceChange item={item} />
        ) : (
          <p className="text-small font-semibold text-muted">Unavailable: no shop sells it right now</p>
        )}
        {showVerdict && item.available && item.reason ? (
          <p className="line-clamp-2 text-small text-ink-secondary">{item.reason}</p>
        ) : null}
      </div>

      <div className="flex shrink-0 flex-col items-end gap-2 text-right">
        <p className="font-display text-heading-3 tabular-nums text-ink">
          {item.price !== null && item.currency
            ? formatPrice(item.price, item.currency)
            : item.price_at_search !== null
              ? formatPrice(item.price_at_search, "TND")
              : "—"}
        </p>
        {showVerdict && item.available ? <VerdictBadge verdict={toVerdictStatus(item.verdict)} /> : null}
      </div>
    </li>
  );
}

/**
 * Every product of a saved text search, paged, with today's prices and verdicts and the
 * same "why these results" notice as the search page. Read with GET /search/{id}:
 * it runs the stored search again and adds no history row.
 */
function AllResults({ searchId }: { searchId: number }) {
  const router = useRouter();
  const [page, setPage] = useState(1);
  const query = useQuery({
    queryKey: searchQueryKeys.page(searchId, { page, page_size: PAGE_SIZE }),
    queryFn: () => getSearchPage(searchId, { page, page_size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
  });
  const data = query.data;

  if (!data) {
    return query.isError ? (
      <p role="alert" className="text-small text-muted">
        The products could not be loaded.{" "}
        <button type="button" onClick={() => void query.refetch()} className="font-semibold text-primary hover:underline">
          Try again
        </button>
      </p>
    ) : (
      <div aria-busy="true" aria-label="Loading the products" className="grid gap-5 sm:grid-cols-2">
        {Array.from({ length: 4 }, (_, index) => (
          <div key={index} className="h-64 animate-pulse rounded-lg bg-card" />
        ))}
      </div>
    );
  }

  const pageCount = Math.ceil(data.total / PAGE_SIZE);
  return (
    <section aria-label="Products found" className="flex min-w-0 flex-col gap-4">
      <SearchExplainNotice
        explain={data.explain}
        total={data.total}
        cap={data.filters.max_price_used}
        query={data.query}
        minSimilarity={data.filters.match === "similar" ? data.filters.min_similarity : null}
        onShowAboveCap={(amount) => router.push(`/search?${toSearchParams(searchWithAmount(data, amount)).toString()}`)}
        onBroaden={(similarity) => {
          const cap = data.filters.max_price_used;
          const next = searchWithAmount(data, cap != null ? Number(cap) : 0, similarity);
          if (cap == null) next.maxPrice = undefined;
          router.push(`/search?${toSearchParams(next).toString()}`);
        }}
      />
      <p className="text-small text-muted">
        {data.total} {data.total === 1 ? "product" : "products"} · prices and verdicts are today&rsquo;s.
      </p>
      <div className="grid gap-5 sm:grid-cols-2">
        {data.items.map((product) => (
          <ProductCard key={product.id} product={product} showVerdict={data.has_budget} />
        ))}
      </div>
      {pageCount > 1 ? (
        <nav aria-label="Result pages" className="flex flex-col items-center gap-3 sm:flex-row sm:justify-center">
          <Button className="w-full sm:w-36" disabled={page <= 1} onClick={() => setPage((current) => current - 1)}>
            Previous
          </Button>
          <p className="text-small text-muted">
            Page {page} of {pageCount}
          </p>
          <Button className="w-full sm:w-36" disabled={page >= pageCount} onClick={() => setPage((current) => current + 1)}>
            Next
          </Button>
        </nav>
      ) : null}
    </section>
  );
}

/** /search/history/[id]: one past search with the products it found, priced and judged today. */
export function SearchHistoryDetailClient({ searchId }: { searchId: number }) {
  const router = useRouter();
  const queryClient = useQueryClient();

  const detailQuery = useQuery({
    queryKey: searchQueryKeys.historyDetail(searchId),
    queryFn: () => getSearchHistoryDetail(searchId),
  });
  const deleteMutation = useMutation({
    mutationFn: () => deleteSearch(searchId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: searchQueryKeys.history });
      router.push("/search/history");
    },
  });

  if (detailQuery.isLoading) {
    return (
      <PageContainer>
        <div aria-busy="true" aria-label="Loading the search" className="space-y-4">
          <div className="h-10 w-2/3 animate-pulse rounded-md bg-card" />
          {Array.from({ length: 3 }, (_, index) => (
            <div key={index} className="h-28 animate-pulse rounded-lg bg-card" />
          ))}
        </div>
      </PageContainer>
    );
  }

  if (detailQuery.isError || !detailQuery.data) {
    const notFound = isApiError(detailQuery.error) && detailQuery.error.status === 404;
    return (
      <PageContainer>
        <section className="rounded-lg border border-line bg-surface px-6 py-12 text-center shadow-card">
          <h1 className="font-display text-heading-2 text-ink">
            {notFound ? "Search not found" : "We couldn’t load this search"}
          </h1>
          <p className="mx-auto mt-3 max-w-lg text-body text-muted">
            {notFound ? "It may have been deleted from your history." : "Try again in a moment."}
          </p>
          <div className="mt-6 flex justify-center gap-3">
            <Link href="/search/history" className={SECONDARY_LINK}>
              Back to history
            </Link>
            {notFound ? null : (
              <Button className="w-auto" onClick={() => void detailQuery.refetch()}>
                Try again
              </Button>
            )}
          </div>
        </section>
      </PageContainer>
    );
  }

  const search = detailQuery.data;
  const canRerun = searchAgainHref(search) !== null;

  return (
    <PageContainer>
      <PageHeader
        title={search.label}
        description={`${search.type === "photo" ? "Photo search" : "Search"} · ${formatSearchDate(search.created_at)} · ${formatResultCount(search.result_count)}`}
        actions={
          <>
            <Link href="/search/history" className={SECONDARY_LINK}>
              Back to history
            </Link>
            {canRerun ? (
              <Link
                href={searchAgainHref(search) ?? "/search"}
                className={PRIMARY_LINK}
              >
                Search again
              </Link>
            ) : null}
          </>
        }
      />

      {canRerun ? (
        <AllResults searchId={searchId} />
      ) : search.results.length === 0 ? (
        <section className="rounded-lg border border-line bg-surface px-6 py-12 text-center">
          <h2 className="font-display text-heading-3 text-ink">No products were found</h2>
          <p className="mx-auto mt-2 max-w-lg text-body text-muted">
            {canRerun ? "Search again: your shops may have new products since." : "Try a new search."}
          </p>
          <Link href="/search" className={`${SECONDARY_LINK} mt-6`}>
            New search
          </Link>
        </section>
      ) : (
        <section aria-label="Products found" className="flex flex-col gap-3">
          <p className="text-small text-muted">
            Prices and verdicts are today&rsquo;s. The order is the one from the day you searched.
          </p>
          <ul className="flex flex-col gap-3">
            {search.results.map((item) => (
              <ResultRow key={item.product_id} item={item} showVerdict={search.has_budget} />
            ))}
          </ul>
        </section>
      )}

      <div className="flex flex-col items-center gap-2">
        <button
          type="button"
          onClick={() => deleteMutation.mutate()}
          disabled={deleteMutation.isPending}
          className="inline-flex min-h-10 items-center text-small font-semibold text-signal-over hover:underline disabled:opacity-60"
        >
          {deleteMutation.isPending ? "Deleting…" : "Delete this search"}
        </button>
        {deleteMutation.isError ? (
          <p role="alert" className="text-small text-signal-over">
            The search could not be deleted. Try again.
          </p>
        ) : null}
      </div>
    </PageContainer>
  );
}
