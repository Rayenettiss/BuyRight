"use client";

import Image from "next/image";
import Link from "next/link";
import { useState } from "react";
import type { ProductListItem } from "@/types/products";
import { toVerdictStatus } from "@/types/products";
import { WishlistButton } from "@/components/wishlist/WishlistButton";
import { VerdictBadge } from "./VerdictBadge";

interface ProductCardProps {
  product: ProductListItem;
  /** False when the user has no budget yet (rule 20): no verdict badge is shown. */
  showVerdict?: boolean;
  /** Keeps the space of the reason line when there is none yet (live finds: no jump when it arrives). */
  reserveReason?: boolean;
}

export function formatPrice(price: string, currency: string): string {
  if (!price) return "Price unavailable";
  const amount = Number(price);
  if (!Number.isFinite(amount)) return `${price} ${currency}`;

  try {
    return new Intl.NumberFormat("fr-TN", {
      style: "currency",
      currency,
      minimumFractionDigits: 0,
      maximumFractionDigits: 3,
    }).format(amount);
  } catch {
    return `${new Intl.NumberFormat("fr-TN").format(amount)} ${currency}`;
  }
}

function ProductImageFallback({ name }: { name: string }) {
  return (
    <div
      role="img"
      aria-label={`No image available for ${name}`}
      className="flex size-full items-center justify-center bg-card text-muted"
    >
      <div className="flex flex-col items-center gap-2">
        <svg viewBox="0 0 48 48" className="size-12" fill="none" aria-hidden="true">
          <rect x="6" y="9" width="36" height="26" rx="3" stroke="currentColor" strokeWidth="2" />
          <path d="M17 41h14M24 35v6M11 29l9-9 6 6 5-5 6 8" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
          <circle cx="32" cy="17" r="2.5" fill="currentColor" />
        </svg>
        <span className="text-small">No photo</span>
      </div>
    </div>
  );
}

export function ProductCard({ product, showVerdict = true, reserveReason = false }: ProductCardProps) {
  const [imageFailed, setImageFailed] = useState(false);
  const showImage = Boolean(product.image_url) && !imageFailed;
  const reason = product.reasons[0]?.text || product.reason;
  const verdict = toVerdictStatus(product.verdict);

  return (
    <article className="relative flex h-full flex-col overflow-hidden rounded-lg border border-line bg-surface shadow-card transition-shadow focus-within:shadow-raised hover:shadow-raised">
      <div className="relative aspect-[2/1] overflow-hidden bg-card">
        {showImage ? (
          <Image
            src={product.image_url!}
            alt=""
            fill
            sizes="(max-width: 640px) 100vw, (max-width: 1024px) 50vw, 33vw"
            unoptimized
            onError={() => setImageFailed(true)}
            className="object-contain p-5"
          />
        ) : (
          <ProductImageFallback name={product.name} />
        )}
        <WishlistButton productId={product.id} productName={product.name} className="absolute right-3 top-3 z-10" />
      </div>

      <div className="flex flex-1 flex-col gap-3 p-5">
        <div className="flex min-h-7 flex-wrap items-center justify-between gap-2">
          <span className="min-w-0 truncate text-small text-muted">{product.brand || product.shop.name}</span>
          {showVerdict ? <VerdictBadge verdict={verdict} /> : null}
        </div>

        <h2 className="line-clamp-2 min-h-14 text-heading-3 text-ink">
          <Link
            href={`/products/${product.id}`}
            className="after:absolute after:inset-0 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
          >
            {product.name}
          </Link>
        </h2>

        <div className="flex items-end justify-between gap-3">
          <div>
            <p className="font-display text-figure text-ink">{formatPrice(product.price, product.currency)}</p>
            <p className="text-small text-muted">
              at {product.shop.name}
              {product.price_stale ? " · price to confirm" : ""}
            </p>
          </div>
          {showVerdict && product.score !== null ? (
            <p className="shrink-0 text-small text-muted">
              <span className="font-display text-heading-3 text-ink">{product.score}</span>/100
            </p>
          ) : null}
        </div>

        {showVerdict && (reason || reserveReason || product.blocker) ? (
          product.blocker ? (
            <div className="flex flex-col gap-1 border-t border-line pt-3 text-small">
              <p className={`line-clamp-1 font-semibold ${verdict === "over" ? "text-signal-over" : "text-(--color-signal-stretch-text)"}`}>
                {product.blocker.text}
              </p>
              <p className="line-clamp-1 text-ink-secondary">{reason}</p>
            </div>
          ) : (
            <p className={`line-clamp-2 border-t border-line pt-3 text-small text-ink-secondary ${reserveReason ? "min-h-[calc(2lh+0.75rem+1px)]" : ""}`}>
              {reason}
            </p>
          )
        ) : null}
      </div>
    </article>
  );
}
