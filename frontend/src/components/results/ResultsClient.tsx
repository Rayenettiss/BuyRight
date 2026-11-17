"use client";

import Link from "next/link";
import { useMemo, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";

import { ProductCard } from "@/components/products/ProductCard";
import { ResultsToolbar } from "@/components/results/ResultsToolbar";
import { Button } from "@/components/ui/Button";
import { isApiError } from "@/lib/api/errors";
import {
  getProductVerdictCounts,
  getProducts,
  productQueryKeys,
  type ProductListParams,
  type ProductVerdictCounts,
} from "@/lib/api/products";
import type { ProductSortOrder, VerdictFilter, VerdictStatus } from "@/types/products";
import { toApiVerdict } from "@/types/products";

const VERDICT_STATUSES: VerdictStatus[] = ["fits", "stretch", "over"];
const PAGE_SIZE = 20;
const EMPTY_COUNTS: ProductVerdictCounts = {
  fits: 0,
  stretch: 0,
  over: 0,
  "no-verdict": 0,
};

function LoadingState() {
  return (
    <div aria-label="Chargement des résultats" aria-busy="true" className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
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
      return filtered.sort((left, right) => left.name.localeCompare(right.name, "fr"));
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
    <main className="min-h-screen flex-1 bg-page px-4 py-8 sm:px-6 sm:py-10 lg:px-8">
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-6 sm:gap-8">
        <header className="flex flex-col gap-3">
          <p className="text-label uppercase text-primary">Recommandations BuyRight</p>
          <div>
            <h1 className="font-display text-heading-1 text-ink">Vos résultats</h1>
            <p className="mt-2 max-w-2xl text-body text-muted">
              Comparez les produits et repérez leur verdict en un coup d’œil.
            </p>
          </div>
          <p className="rounded-md border border-line bg-surface px-4 py-3 text-small text-muted">
            Les produits, prix et verdicts sont chargés depuis votre catalogue BuyRight.
          </p>
        </header>

        {productsQuery.isLoading ? <LoadingState /> : null}

        {productsQuery.isError ? (
          <MessageState
            title={
              isApiError(productsQuery.error) && productsQuery.error.status === 401
                ? "Connexion requise"
                : "Impossible de charger les résultats"
            }
            message={
              isApiError(productsQuery.error) && productsQuery.error.status === 401
                ? "Votre session a expiré. Reconnectez-vous pour afficher vos recommandations."
                : "Les recommandations ne sont pas disponibles pour le moment. Réessayez dans un instant."
            }
          >
            {isApiError(productsQuery.error) && productsQuery.error.status === 401 ? (
              <Link
                href="/login"
                className="inline-flex min-h-11 w-full items-center justify-center rounded-md bg-primary px-5 text-body font-semibold text-on-primary hover:bg-primary-hover"
              >
                Se connecter
              </Link>
            ) : (
              <button
                type="button"
                onClick={() => void productsQuery.refetch()}
                className="inline-flex min-h-11 w-full items-center justify-center rounded-md bg-primary px-5 text-body font-semibold text-on-primary hover:bg-primary-hover"
              >
                Réessayer
              </button>
            )}
          </MessageState>
        ) : null}

        {!productsQuery.isLoading && !productsQuery.isError && totalProducts === 0 ? (
          <MessageState
            title="Aucun résultat pour le moment"
            message="Aucun produit correspondant n’est actuellement disponible dans le catalogue."
          />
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
                title="Aucun produit pour ce verdict"
                message="Essayez un autre filtre pour afficher davantage de résultats."
              />
            ) : (
              <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
                {visibleProducts.map((product) => (
                  <ProductCard key={product.id} product={product} />
                ))}
              </div>
            )}

            {pageCount > 1 ? (
              <nav aria-label="Pages de résultats" className="flex flex-col items-center gap-3 sm:flex-row sm:justify-center">
                <Button
                  variant="primary"
                  className="w-full sm:w-36"
                  disabled={page <= 1}
                  onClick={() => setPage((current) => Math.max(current - 1, 1))}
                >
                  Précédent
                </Button>
                <p aria-live="polite" className="text-small text-muted">
                  Page {page} sur {pageCount} · {resultCount} produits
                </p>
                <Button
                  variant="primary"
                  className="w-full sm:w-36"
                  disabled={page >= pageCount}
                  onClick={() => setPage((current) => Math.min(current + 1, pageCount))}
                >
                  Suivant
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
            Réinitialiser les filtres
          </Button>
        </div>

        <p className="text-center text-small text-muted">
          {VERDICT_STATUSES.length} verdicts disponibles · Les verdicts affichés viennent de BuyRight.
        </p>
      </div>
    </main>
  );
}