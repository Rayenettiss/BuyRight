"use client";

import Image from "next/image";
import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { PageContainer } from "@/components/app/PageContainer";
import { AdvicePanel } from "@/components/products/AdvicePanel";
import { GoToShopButton } from "@/components/products/GoToShopButton";
import { InstalmentSimulation } from "@/components/products/InstalmentSimulation";
import { VerdictBadge } from "@/components/products/VerdictBadge";
import { WishlistButton } from "@/components/wishlist/WishlistButton";
import { getProductDetail } from "@/lib/api/products";
import { isApiError } from "@/lib/api/errors";
import type { ProductDetail, ProductOffer } from "@/types/products";
import { toVerdictStatus } from "@/types/products";

interface ProductDetailClientProps {
  productId: number;
}

const AVAILABILITY_LABELS: Record<string, string> = {
  in_stock: "In stock",
  out_of_stock: "Out of stock",
  unavailable: "Unavailable",
  unknown: "Availability unknown",
};

function formatPrice(price: string, currency: string): string {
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

function displayValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function formatSpecificationName(value: string): string {
  return value
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (character) => character.toLocaleUpperCase("en"));
}

function safeShopUrl(value: string): string | null {
  try {
    const url = new URL(value);
    return url.protocol === "http:" || url.protocol === "https:" ? url.toString() : null;
  } catch {
    return null;
  }
}

function availabilityLabel(value: string): string {
  return (
    AVAILABILITY_LABELS[value.toLocaleLowerCase("en-US")] ??
    value.replace(/[_-]+/g, " ")
  );
}

function PageFrame({ children }: { children: React.ReactNode }) {
  return <PageContainer>{children}</PageContainer>;
}

function PageMessage({
  title,
  message,
  action,
}: {
  title: string;
  message: string;
  action?: React.ReactNode;
}) {
  return (
    <PageFrame>
      <section className="rounded-lg border border-line bg-surface px-6 py-12 text-center shadow-card">
        <h1 className="font-display text-heading-2 text-ink">{title}</h1>
        <p className="mx-auto mt-3 max-w-lg text-body text-muted">{message}</p>
        {action ? <div className="mx-auto mt-6 max-w-xs">{action}</div> : null}
      </section>
    </PageFrame>
  );
}

function ProductImage({ product }: { product: ProductDetail }) {
  const [failed, setFailed] = useState(false);
  const imageUrl = product.image_url;

  return (
    <div className="relative flex aspect-square items-center justify-center overflow-hidden rounded-lg border border-line bg-surface p-5">
      {imageUrl && !failed ? (
        <Image
          src={imageUrl}
          alt={product.name}
          fill
          sizes="(max-width: 768px) 100vw, 50vw"
          unoptimized
          onError={() => setFailed(true)}
          className="object-contain p-6"
        />
      ) : (
        <div
          role="img"
          aria-label={`No image available for ${product.name}`}
          className="flex size-full min-h-64 flex-col items-center justify-center gap-3 rounded-md bg-card text-muted"
        >
          <svg viewBox="0 0 48 48" className="size-14" fill="none" aria-hidden="true">
            <rect x="6" y="9" width="36" height="26" rx="3" stroke="currentColor" strokeWidth="2" />
            <path d="M17 41h14M24 35v6M11 29l9-9 6 6 5-5 6 8" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
            <circle cx="32" cy="17" r="2.5" fill="currentColor" />
          </svg>
          <span className="text-small">No photo</span>
        </div>
      )}
    </div>
  );
}

function Specifications({ specifications }: { specifications: ProductDetail["specifications"] }) {
  const entries = Object.entries(specifications ?? {});

  return (
    <section className="rounded-lg border border-line bg-surface p-5 shadow-card sm:p-6">
      <h2 className="font-display text-heading-3 text-ink">Specifications</h2>
      {entries.length ? (
        <dl className="mt-4 grid gap-3 sm:grid-cols-2">
          {entries.map(([key, value]) => (
            <div key={key} className="rounded-md bg-page px-4 py-3">
              <dt className="text-label text-muted">{formatSpecificationName(key)}</dt>
              <dd className="mt-1 break-words text-body text-ink">{displayValue(value)}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="mt-3 text-body text-muted">No specifications available.</p>
      )}
    </section>
  );
}

function affordableFromLabel(affordable: NonNullable<ProductDetail["affordable_from"]>): string {
  if (affordable.code === "now") return "Today";
  if (!affordable.date) return "Not yet";
  const [year, month, day] = affordable.date.split("-").map(Number);
  // A local date: new Date("YYYY-MM-DD") is UTC and can show the day before.
  return new Date(year, month - 1, day).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

function VerdictSection({ product }: { product: ProductDetail }) {
  const verdict = toVerdictStatus(product.verdict);

  return (
    <section className="rounded-lg border border-line bg-surface p-5 shadow-card sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-display text-heading-3 text-ink">Your verdict</h2>
        {verdict !== null ? (
          <VerdictBadge verdict={verdict} />
        ) : (
          <span className="inline-flex min-h-7 items-center rounded-pill bg-card px-3 py-1 text-label text-muted">
            No verdict yet
          </span>
        )}
      </div>

      <div className="mt-4 rounded-md bg-page p-4">
        <h3 className="text-label font-semibold text-ink">Why this verdict?</h3>
        <p className="mt-2 text-body leading-relaxed text-ink-secondary">{product.reason}</p>
        {product.price_stale ? (
          <p className="mt-2 text-small text-muted">
            The shop could not confirm this price in the last 24 hours. Check it on the shop before buying.
          </p>
        ) : null}
      </div>

      {product.has_budget && verdict !== null ? (
        <dl className="mt-4 grid gap-3 sm:grid-cols-2">
          <div className="rounded-md border border-line px-4 py-3">
            <dt className="text-label text-muted">Pay in cash</dt>
            <dd className="mt-1 text-body font-semibold text-ink">
              {product.cash_allowed ? "Possible" : "Not possible"}
            </dd>
          </div>
          {product.affordable_from ? (
            <div className="rounded-md border border-line px-4 py-3 sm:col-span-2">
              <dt className="text-label text-muted">Affordable from</dt>
              <dd className="mt-1 text-body font-semibold text-ink">
                {affordableFromLabel(product.affordable_from)}
              </dd>
              <p className="mt-1 text-small text-muted">{product.affordable_from.text}</p>
            </div>
          ) : null}
          {product.months_to_save !== null ? (
            <div className="rounded-md border border-line px-4 py-3">
              <dt className="text-label text-muted">Estimated time to save</dt>
              <dd className="mt-1 text-body font-semibold text-ink">
                {product.months_to_save} months
              </dd>
            </div>
          ) : null}
          {product.feasible_instalment ? (
            <div className="rounded-md border border-line px-4 py-3 sm:col-span-2">
              <dt className="text-label text-muted">Instalment option</dt>
              <dd className="mt-1 text-body font-semibold text-ink">
                {product.feasible_instalment.num_months} × {formatPrice(
                  product.feasible_instalment.monthly_amount,
                  product.best_offer?.currency ?? "TND",
                )} / month, total {formatPrice(
                  product.feasible_instalment.total,
                  product.best_offer?.currency ?? "TND",
                )}
              </dd>
            </div>
          ) : null}
        </dl>
      ) : null}
    </section>
  );
}

const CRITERIA: { key: "need_match" | "payment_fit" | "value_for_price" | "budget_fit"; label: string }[] = [
  { key: "need_match", label: "Matches what you want" },
  { key: "payment_fit", label: "Easy to pay" },
  { key: "value_for_price", label: "Price vs similar products" },
  { key: "budget_fit", label: "Share of your budget" },
];

function ScoreSection({ product }: { product: ProductDetail }) {
  const { score, score_breakdown: breakdown, reasons } = product;
  return (
    <section className="rounded-lg border border-line bg-surface p-5 shadow-card sm:p-6">
      <h2 className="font-display text-heading-3 text-ink">BuyRight score</h2>
      <p className="mt-3 font-display text-figure text-ink">
        {score === null ? "Not available" : `${score}/100`}
      </p>
      {breakdown ? (
        <dl className="mt-4 space-y-3">
          {CRITERIA.map(({ key, label }) => {
            const value = breakdown[key];
            return (
              <div key={key}>
                <div className="flex items-baseline justify-between gap-3 text-small">
                  <dt className="text-ink-secondary">{label}</dt>
                  <dd className="font-semibold text-ink">{value === null ? "No budget" : value}</dd>
                </div>
                <div className="mt-1 h-1.5 rounded-pill bg-page" aria-hidden="true">
                  <div className="h-full rounded-pill bg-primary" style={{ width: `${value ?? 0}%` }} />
                </div>
              </div>
            );
          })}
        </dl>
      ) : null}
      {reasons.length > 0 ? (
        <div className="mt-5 rounded-md bg-page p-4">
          <h3 className="text-label font-semibold text-ink">Why we recommend it</h3>
          <ul className="mt-2 space-y-1 text-small leading-relaxed text-ink-secondary">
            {reasons.map((reason) => (
              <li key={reason.code}>• {reason.text}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}

function OfferCard({ offer, selected }: { offer: ProductOffer; selected: boolean }) {
  const shopUrl = selected ? safeShopUrl(offer.product_url) : null;

  return (
    <article className={`rounded-lg border p-4 ${selected ? "border-primary bg-selected" : "border-line bg-surface"}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-body font-semibold text-ink">{offer.shop.name}</h3>
          <p className="mt-1 text-small text-muted">{availabilityLabel(offer.availability)}</p>
        </div>
        {selected ? (
          <span className="rounded-pill bg-primary px-3 py-1 text-label text-on-primary">
            Best offer
          </span>
        ) : null}
      </div>
      <p className="mt-4 font-display text-heading-2 text-ink">
        {formatPrice(offer.price, offer.currency)}
      </p>
      {selected && shopUrl ? (
        <GoToShopButton offerId={offer.id} url={shopUrl} shopName={offer.shop.name} />
      ) : selected ? (
        <p className="mt-3 text-small text-muted">The link to this offer is not available.</p>
      ) : null}
    </article>
  );
}

function ProductDetailView({ product }: { product: ProductDetail }) {
  const verdict = toVerdictStatus(product.verdict);

  return (
    <PageFrame>
      <header className="flex flex-col gap-3">
        <Link href="/results" className="w-fit text-small font-semibold text-primary hover:underline">
          ← Back to results
        </Link>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0">
            {product.brand ? <p className="text-body text-muted">{product.brand}</p> : null}
            <h1 className="font-display text-heading-2 text-ink">{product.name}</h1>
          </div>
          <div className="flex shrink-0 flex-wrap items-center gap-3">
            {verdict !== null ? <VerdictBadge verdict={verdict} className="w-fit" /> : null}
            <WishlistButton productId={product.id} productName={product.name} variant="full" />
          </div>
        </div>
      </header>

      <div className="grid gap-5 lg:grid-cols-2 lg:items-start">
        <ProductImage product={product} />
        <div className="flex flex-col gap-5">
          <VerdictSection product={product} />
          {product.instalment_simulation.length > 0 ? (
            <InstalmentSimulation plans={product.instalment_simulation} />
          ) : null}
          <ScoreSection product={product} />
        </div>
      </div>

      {product.best_offer !== null ? <AdvicePanel productId={product.id} /> : null}

      {product.description ? (
        <section className="rounded-lg border border-line bg-surface p-5 shadow-card sm:p-6">
          <h2 className="font-display text-heading-3 text-ink">Description</h2>
          <p className="mt-3 whitespace-pre-line text-body leading-relaxed text-ink-secondary">
            {product.description}
          </p>
        </section>
      ) : null}

      <Specifications specifications={product.specifications} />

      <section className="rounded-lg border border-line bg-surface p-5 shadow-card sm:p-6">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h2 className="font-display text-heading-3 text-ink">Shop offers</h2>
            <p className="mt-1 text-small text-muted">
              Availability is as reported by the shops.
            </p>
          </div>
        </div>
        {product.offers.length ? (
          <div className="mt-4 grid gap-3 md:grid-cols-2">
            {product.offers.map((offer) => (
              <OfferCard
                key={offer.id}
                offer={offer}
                selected={offer.id === product.best_offer?.id}
              />
            ))}
          </div>
        ) : (
          <p className="mt-4 rounded-md bg-page p-4 text-body text-muted">
            No offer is saved for this product yet.
          </p>
        )}
        {product.best_offer === null ? (
          <p className="mt-4 text-small text-muted">
            BuyRight did not pick a buyable offer.
          </p>
        ) : null}
      </section>
    </PageFrame>
  );
}

export function ProductDetailClient({ productId }: ProductDetailClientProps) {
  const { data, error, isError, isLoading, refetch } = useQuery({
    queryKey: ["product-detail", productId],
    queryFn: () => getProductDetail(productId),
  });

  if (isLoading) {
    return (
      <PageFrame>
        <div aria-label="Loading product" aria-busy="true" className="grid gap-5 lg:grid-cols-2">
          <div className="aspect-square animate-pulse rounded-lg bg-card" />
          <div className="space-y-5">
            <div className="h-56 animate-pulse rounded-lg bg-card" />
            <div className="h-48 animate-pulse rounded-lg bg-card" />
          </div>
        </div>
      </PageFrame>
    );
  }

  if (isError) {
    const notFound = isApiError(error) && error.status === 404;

    return (
      <PageMessage
        title={notFound ? "Product not found" : "We couldn\u2019t load this product"}
        message={
          notFound
            ? "This product does not exist or is no longer in the catalogue."
            : "Product details are not available right now."
        }
        action={
          <div className="flex flex-col gap-3">
            {!notFound ? (
              <button
                type="button"
                onClick={() => void refetch()}
                className="inline-flex min-h-11 items-center justify-center rounded-md bg-primary px-5 text-body font-semibold text-on-primary transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
              >
                Try again
              </button>
            ) : null}
            <Link
              href="/results"
              className="inline-flex min-h-11 items-center justify-center rounded-md border border-line px-5 text-body font-semibold text-primary hover:bg-selected focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
            >
              Back to results
            </Link>
          </div>
        }
      />
    );
  }

  if (!data) {
    return (
      <PageMessage
        title="Product not found"
        message="No information was returned for this product."
      />
    );
  }

  return <ProductDetailView product={data} />;
}
