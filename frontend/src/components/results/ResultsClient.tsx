"use client";

import Link from "next/link";
import { useMemo, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";

import { ProductCard } from "@/components/products/ProductCard";
import { ResultsToolbar } from "@/components/results/ResultsToolbar";
import { PageContainer, PageHeader, SECONDARY_LINK } from "@/components/app/PageContainer";
import { Button } from "@/components/ui/Button";
import { isApiError } from "@/lib/api/errors";
import {
  getProductVerdictCounts,
  getProducts,
  productQueryKeys,
  type ProductListParams,
  type ProductVerdictCounts,
} from "@/lib/api/products";
import type { ProductSortOrder, VerdictFilter } from "@/types/products";
import { toApiVerdict } from "@/types/products";

const PAGE_SIZE = 20;
const EMPTY_COUNTS: ProductVerdictCounts = {
  fits: 0,
  stretch: 0,
  over: 0,
  "no-verdict": 0,
};

function LoadingState() {
  return (
    <div aria-label="Loading results" aria-busy="true" className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
      {Array.from({ length: 3 }, (_, index) => (
        <div key={index} className="overflow-hidden rounded-lg border border-line bg-surface">
          <div className="aspect-[4/3] animate-pulse bg-card" />
          <div className="space-y-4 p-5">
            <div className="h-4 w-1/3 animate-pulse rounded-sm bg-card" />
            <div className="h-6 w-4/5 animate-pulse rounded-sm bg-card" />
            <div className="h-7 w-2/5 animate-pulse rounded-sm bg-card" />
          </div>
        </div>
      ))}
    </div>
  );
}

function MessageState({
  title,
  message,
  children,
}: {
  title: string;
  message: string;
  children?: ReactNode;
}) {
  return (
    <section className="rounded-lg border border-line bg-surface px-6 py-12 text-center">
      <h2 className="font-display text-heading-3 text-ink">{title}</h2>
      <p className="mx-auto mt-2 max-w-lg text-body text-muted">{message}</p>
      {children ? <div className="mx-auto mt-6 max-w-xs">{children}</div> : null}
    </section>
  );
}

function getPageCounts(
  products: { verdict: "in_budget" | "stretch" | "over_budget" | null }[],
): ProductVerdictCounts {
  return products.reduce<ProductVerdictCounts>(
    (counts, product) => {
      if (product.verdict === null) counts["no-verdict"] += 1;
      else if (product.verdict === "in_budget") counts.fits += 1;
      else if (product.verdict === "stretch") counts.stretch += 1;
      else counts.over += 1;
      return counts;
    },
    { ...EMPTY_COUNTS },
  );
}

export function ResultsClient() {
  const [filter, setFilter] = useState<VerdictFilter>("all");
  const [sortOrder, setSortOrder] = useState<ProductSortOrder>("default");
  const [page, setPage] = useState(1);

  const apiSort: ProductListParams["sort"] =
    sortOrder === "price-ascending"
      ? "price_asc"
      : sortOrder === "price-descending"
        ? "price_desc"
        : "verdict";
  const apiVerdict =
    filter === "all" || filter === "no-verdict" ? undefined : [toApiVerdict(filter)];
  const params: ProductListParams = {
    page,
    page_size: PAGE_SIZE,
    sort: apiSort,
    ...(apiVerdict ? { verdict: apiVerdict } : {}),
  };

  const productsQuery = useQuery({
    queryKey: productQueryKeys.list(params),
    queryFn: () => getProducts(params),
  });
  const countsQuery = useQuery({
    queryKey: productQueryKeys.counts,
    queryFn: getProductVerdictCounts,
  });

  const visibleProducts = useMemo(() => {
    const items = productsQuery.data?.items ?? [];
    const filtered = filter === "no-verdict" ? items.filter((item) => item.verdict === null) : [...items];
    if (sortOrder === "name-ascending") {
      return filtered.sort((left, right) => left.name.localeCompare(right.name, "en"));
    }
    return filtered;
  }, [filter, productsQuery.data?.items, sortOrder]);

  const counts = countsQuery.data ?? getPageCounts(productsQuery.data?.items ?? []);
  const resultCount =
    filter === "no-verdict"
      ? productsQuery.data?.has_budget
        ? 0
        : productsQuery.data?.total ?? 0
      : productsQuery.data?.total ?? 0;
  const pageCount = Math.ceil(resultCount / PAGE_SIZE);
  const totalProducts = Object.values(counts).reduce((sum, count) => sum + count, 0);

  return (
    <PageContainer>
      <PageHeader
        title="Your results"
        description="Compare products and see their verdict at a glance."
        actions={
          <Link href="/" className={SECONDARY_LINK}>
            Back to dashboard
          </Link>
        }
      />

        {productsQuery.isLoading ? <LoadingState /> : null}

        {productsQuery.isError ? (
          <MessageState
            title={
              isApiError(productsQuery.error) && productsQuery.error.status === 401
                ? "Sign-in required"
                : "We couldn\u2019t load your results"
            }
            message={
              isApiError(productsQuery.error) && productsQuery.error.status === 401
                ? "Your session has expired. Sign in again to see your recommendations."
                : "Recommendations are not available right now. Try again in a moment."
            }
          >
            {isApiError(productsQuery.error) && productsQuery.error.status === 401 ? (
              <Link
                href="/login"
                className="inline-flex min-h-11 w-full items-center justify-center rounded-md bg-primary px-5 text-body font-semibold text-on-primary hover:bg-primary-hover"
              >
                Sign in
              </Link>
            ) : (
              <button
                type="button"
                onClick={() => void productsQuery.refetch()}
                className="inline-flex min-h-11 w-full items-center justify-center rounded-md bg-primary px-5 text-body font-semibold text-on-primary hover:bg-primary-hover"
              >
                Try again
              </button>
            )}
          </MessageState>
        ) : null}

        {!productsQuery.isLoading && !productsQuery.isError && totalProducts === 0 ? (
          <MessageState
            title="No products yet"
            message="Your results only show products from your own categories and shops. Start a scan to fill them, or add more categories and shops."
          >
            <div className="flex flex-col gap-3">
              <Link
                href="/scan"
                className="inline-flex min-h-11 w-full items-center justify-center rounded-md bg-primary px-5 text-body font-semibold text-on-primary hover:bg-primary-hover"
              >
                Start a scan
              </Link>
              <Link href="/onboarding?step=4" className={`${SECONDARY_LINK} w-full`}>
                Edit my categories and shops
              </Link>
            </div>
          </MessageState>
        ) : null}

        {productsQuery.data && totalProducts > 0 ? (
          <>
            <ResultsToolbar
              filter={filter}
              sortOrder={sortOrder}
              counts={counts}
              resultCount={resultCount}
              onFilterChange={(nextFilter) => {
                setFilter(nextFilter);
                setPage(1);
              }}
              onSortChange={(nextSort) => {
                setSortOrder(nextSort);
                setPage(1);
              }}
            />

            {visibleProducts.length === 0 ? (
              <MessageState
                title="No product for this verdict"
                message="Try another filter to see more results."
              />
            ) : (
              <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
                {visibleProducts.map((product) => (
                  <ProductCard key={product.id} product={product} showVerdict={productsQuery.data?.has_budget ?? true} />
                ))}
              </div>
            )}

            {pageCount > 1 ? (
              <nav aria-label="Result pages" className="flex flex-col items-center gap-3 sm:flex-row sm:justify-center">
                <Button
                  variant="primary"
                  className="w-full sm:w-36"
                  disabled={page <= 1}
                  onClick={() => setPage((current) => Math.max(current - 1, 1))}
                >
                  Previous
                </Button>
                <p aria-live="polite" className="text-small text-muted">
                  Page {page} of {pageCount} · {resultCount} products
                </p>
                <Button
                  variant="primary"
                  className="w-full sm:w-36"
                  disabled={page >= pageCount}
                  onClick={() => setPage((current) => Math.min(current + 1, pageCount))}
                >
                  Next
                </Button>
              </nav>
            ) : null}
          </>
        ) : null}

        <div className="flex justify-center">
          <Button
            variant="primary"
            className="max-w-xs"
            onClick={() => {
              setFilter("all");
              setSortOrder("default");
              setPage(1);
            }}
            disabled={filter === "all" && sortOrder === "default" && page === 1}
          >
            Reset filters
          </Button>
        </div>

    </PageContainer>
  );
}