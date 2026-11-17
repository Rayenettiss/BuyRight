"use client";

import { useMemo, useState } from "react";
import { Button } from "@/components/ui/Button";
import { ProductCard } from "@/components/products/ProductCard";
import { ResultsToolbar } from "@/components/results/ResultsToolbar";
import type { ProductResult, ProductSortOrder, VerdictFilter, VerdictStatus } from "@/types/products";

type ResultsState = "loading" | "error" | "success";

interface ResultsClientProps {
  products: ProductResult[];
  state?: ResultsState;
}

const VERDICT_STATUSES: VerdictStatus[] = ["fits", "stretch", "over"];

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

function MessageState({ title, message }: { title: string; message: string }) {
  return (
    <section className="rounded-lg border border-line bg-surface px-6 py-12 text-center">
      <h2 className="font-display text-heading-3 text-ink">{title}</h2>
      <p className="mx-auto mt-2 max-w-lg text-body text-muted">{message}</p>
    </section>
  );
}

export function ResultsClient({ products, state = "success" }: ResultsClientProps) {
  const [filter, setFilter] = useState<VerdictFilter>("all");
  const [sortOrder, setSortOrder] = useState<ProductSortOrder>("default");

  const counts = useMemo(
    () =>
      products.reduce<Record<VerdictStatus, number>>(
        (total, product) => {
          total[product.verdict] += 1;
          return total;
        },
        { fits: 0, stretch: 0, over: 0 },
      ),
    [products],
  );

  const visibleProducts = useMemo(() => {
    const filtered = filter === "all" ? [...products] : products.filter((product) => product.verdict === filter);

    switch (sortOrder) {
      case "price-ascending":
        return filtered.sort((left, right) => left.price - right.price);
      case "price-descending":
        return filtered.sort((left, right) => right.price - left.price);
      case "name-ascending":
        return filtered.sort((left, right) => left.name.localeCompare(right.name, "fr"));
      default:
        return filtered;
    }
  }, [filter, products, sortOrder]);

  return (
    <main className="min-h-screen flex-1 bg-page px-4 py-8 sm:px-6 sm:py-10 lg:px-8">
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-6 sm:gap-8">
        <header className="flex flex-col gap-3">
          <p className="text-label uppercase text-primary">Recommandations BuyRight</p>
          <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
            <div>
              <h1 className="font-display text-heading-1 text-ink">Vos résultats</h1>
              <p className="mt-2 max-w-2xl text-body text-muted">
                Comparez les produits et repérez leur verdict en un coup d’œil.
              </p>
            </div>
          </div>
          <p className="rounded-md border border-line bg-surface px-4 py-3 text-small text-muted">
            Démonstration temporaire : produits et verdicts simulés, sans calcul financier ni recommandation réelle.
          </p>
        </header>

        {state === "loading" ? <LoadingState /> : null}

        {state === "error" ? (
          <MessageState
            title="Impossible de charger les résultats"
            message="Les recommandations ne sont pas disponibles pour le moment. Réessayez un peu plus tard."
          />
        ) : null}

        {state === "success" && products.length === 0 ? (
          <MessageState
            title="Aucun résultat pour le moment"
            message="Les produits apparaîtront ici lorsque le service de recommandations sera connecté."
          />
        ) : null}

        {state === "success" && products.length > 0 ? (
          <>
            <ResultsToolbar
              filter={filter}
              sortOrder={sortOrder}
              counts={counts}
              resultCount={visibleProducts.length}
              onFilterChange={setFilter}
              onSortChange={setSortOrder}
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
          </>
        ) : null}

        <div className="flex justify-center">
          <Button
            variant="primary"
            className="max-w-xs"
            onClick={() => {
              setFilter("all");
              setSortOrder("default");
            }}
            disabled={filter === "all" && sortOrder === "default"}
          >
            Réinitialiser les filtres
          </Button>
        </div>

        <p className="text-center text-small text-muted">
          {VERDICT_STATUSES.length} verdicts disponibles · Les verdicts réels viendront de l’API recommandations.
        </p>
      </div>
    </main>
  );
}
