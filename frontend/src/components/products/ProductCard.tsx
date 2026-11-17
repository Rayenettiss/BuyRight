"use client";

import Image from "next/image";
import Link from "next/link";
import { useState } from "react";
import type { ProductResult } from "@/types/products";
import { VerdictBadge } from "./VerdictBadge";

interface ProductCardProps {
  product: ProductResult;
}

function formatPrice(price: number, currency: string): string {
  try {
    return new Intl.NumberFormat("fr-TN", {
      style: "currency",
      currency,
      maximumFractionDigits: 3,
    }).format(price);
  } catch {
    return `${new Intl.NumberFormat("fr-TN").format(price)} ${currency}`;
  }
}

function ProductImageFallback({ name }: { name: string }) {
  return (
    <div
      role="img"
      aria-label={`Image indisponible pour ${name}`}
      className="flex size-full min-h-48 items-center justify-center bg-card text-muted"
    >
      <div className="flex flex-col items-center gap-2">
        <svg viewBox="0 0 48 48" className="size-12" fill="none" aria-hidden="true">
          <rect x="6" y="9" width="36" height="26" rx="3" stroke="currentColor" strokeWidth="2" />
          <path d="M17 41h14M24 35v6M11 29l9-9 6 6 5-5 6 8" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
          <circle cx="32" cy="17" r="2.5" fill="currentColor" />
        </svg>
        <span className="text-small">Photo indisponible</span>
      </div>
    </div>
  );
}

export function ProductCard({ product }: ProductCardProps) {
  const [imageFailed, setImageFailed] = useState(false);
  const showImage = product.imageUrl !== null && !imageFailed;

  return (
    <article className="flex h-full flex-col overflow-hidden rounded-lg border border-line bg-surface shadow-card transition-shadow hover:shadow-raised">
      <div className="relative aspect-[4/3] overflow-hidden bg-card">
        {showImage ? (
          <Image
            src={product.imageUrl!}
            alt={product.name}
            fill
            sizes="(max-width: 640px) 100vw, (max-width: 1024px) 50vw, 33vw"
            unoptimized
            onError={() => setImageFailed(true)}
            className="object-contain p-5"
          />
        ) : (
          <ProductImageFallback name={product.name} />
        )}
      </div>

      <div className="flex flex-1 flex-col gap-4 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-small text-muted">{product.brand}</span>
          <VerdictBadge verdict={product.verdict} />
        </div>

        <h2 className="min-h-14 text-heading-3 text-ink">{product.name}</h2>

        <div className="mt-auto space-y-1">
          <p className="font-display text-figure text-ink">
            {formatPrice(product.price, product.currency)}
          </p>
          <p className="text-small text-muted">Chez {product.shopName}</p>
        </div>

        <Link
          href={product.detailHref}
          className="inline-flex min-h-11 items-center justify-center rounded-md border border-line px-4 text-body font-semibold text-primary transition-colors hover:bg-selected focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
        >
          Voir le produit
        </Link>
      </div>
    </article>
  );
}
