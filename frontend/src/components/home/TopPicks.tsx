import Link from "next/link";

import { ProductCard } from "@/components/products/ProductCard";
import type { ProductListItem } from "@/types/products";

export function TopPicksSkeleton() {
  return (
    <div aria-label="Loading top picks" aria-busy="true" className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
      {Array.from({ length: 3 }, (_, index) => (
        <div key={index} className="overflow-hidden rounded-lg border border-line bg-surface">
          <div className="aspect-[4/3] animate-pulse bg-card" />
          <div className="space-y-3 p-5">
            <div className="h-4 w-1/3 animate-pulse rounded-sm bg-card" />
            <div className="h-6 w-4/5 animate-pulse rounded-sm bg-card" />
            <div className="h-7 w-2/5 animate-pulse rounded-sm bg-card" />
          </div>
        </div>
      ))}
    </div>
  );
}

/** "Top picks" grid with a link to all results. */
export function TopPicks({ items, hasBudget }: { items: ProductListItem[]; hasBudget: boolean }) {
  return (
    <section aria-labelledby="top-picks" className="flex flex-col gap-4">
      <div className="flex items-end justify-between gap-3">
        <h2 id="top-picks" className="font-display text-heading-3 text-ink">
          Top picks
        </h2>
        <Link href="/results" className="text-body font-semibold text-primary hover:underline">
          See all results
        </Link>
      </div>
      <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
        {items.map((product) => (
          <ProductCard key={product.id} product={product} showVerdict={hasBudget} />
        ))}
      </div>
    </section>
  );
}
