"use client";

import Image from "next/image";
import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { VerdictBadge } from "@/components/products/VerdictBadge";
import { getProductDetail } from "@/lib/api/products";
import { isApiError } from "@/lib/api/errors";
import type { ProductDetail, ProductOffer } from "@/types/products";
import { toVerdictStatus } from "@/types/products";

interface ProductDetailClientProps {
  productId: number;
}

const AVAILABILITY_LABELS: Record<string, string> = {
  in_stock: "En stock",
  out_of_stock: "Rupture de stock",
  unavailable: "Indisponible",
  unknown: "Disponibilité inconnue",
};

function formatPrice(price: string, currency: string): string {
  const amount = Number(price);
  if (!Number.isFinite(amount)) return `${price} ${currency}`;

  try {
    return new Intl.NumberFormat("fr-TN", {
      style: "currency",
      currency,
      maximumFractionDigits: 3,
    }).format(amount);
  } catch {
    return `${new Intl.NumberFormat("fr-TN").format(amount)} ${currency}`;
  }
}

function displayValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "boolean") return value ? "Oui" : "Non";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function formatSpecificationName(value: string): string {
  return value
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (character) => character.toLocaleUpperCase("fr-TN"));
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
  return (
    <main className="min-h-screen flex-1 bg-page px-4 py-8 sm:px-6 sm:py-10 lg:px-8">
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-6 sm:gap-8">{children}</div>
    </main>
  );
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
          aria-label={`Image indisponible pour ${product.name}`}
          className="flex size-full min-h-64 flex-col items-center justify-center gap-3 rounded-md bg-card text-muted"
        >
          <svg viewBox="0 0 48 48" className="size-14" fill="none" aria-hidden="true">
            <rect x="6" y="9" width="36" height="26" rx="3" stroke="currentColor" strokeWidth="2" />
            <path d="M17 41h14M24 35v6M11 29l9-9 6 6 5-5 6 8" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
            <circle cx="32" cy="17" r="2.5" fill="currentColor" />
          </svg>
          <span className="text-small">Photo indisponible</span>
        </div>
      )}
    </div>
  );
}

function Specifications({ specifications }: { specifications: ProductDetail["specifications"] }) {
  const entries = Object.entries(specifications ?? {});

  return (
    <section className="rounded-lg border border-line bg-surface p-5 shadow-card sm:p-6">
      <h2 className="font-display text-heading-3 text-ink">Caractéristiques techniques</h2>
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
        <p className="mt-3 text-body text-muted">Aucune caractéristique technique renseignée.</p>
      )}
    </section>
  );
}

function VerdictSection({ product }: { product: ProductDetail }) {
  const verdict = toVerdictStatus(product.verdict);

  return (
    <section className="rounded-lg border border-line bg-surface p-5 shadow-card sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-display text-heading-3 text-ink">Votre verdict</h2>
        {verdict !== null ? (
          <VerdictBadge verdict={verdict} />
        ) : (
          <span className="inline-flex min-h-7 items-center rounded-pill bg-card px-3 py-1 text-label text-muted">
            Aucun verdict disponible
          </span>
        )}
      </div>

      <div className="mt-4 rounded-md bg-page p-4">
        <h3 className="text-label font-semibold text-ink">Pourquoi ce verdict ?</h3>
        <p className="mt-2 text-body leading-relaxed text-ink-secondary">{product.reason}</p>
      </div>

      {product.has_budget && verdict !== null ? (
        <dl className="mt-4 grid gap-3 sm:grid-cols-2">
          <div className="rounded-md border border-line px-4 py-3">
            <dt className="text-label text-muted">Paiement comptant</dt>
            <dd className="mt-1 text-body font-semibold text-ink">
              {product.cash_allowed ? "Possible" : "Non possible"}
            </dd>
          </div>
          {product.months_to_save !== null ? (
            <div className="rounded-md border border-line px-4 py-3">
              <dt className="text-label text-muted">Temps d’épargne estimé</dt>
              <dd className="mt-1 text-body font-semibold text-ink">
                {product.months_to_save} mois
              </dd>
            </div>
          ) : null}
          {product.feasible_instalment ? (
            <div className="rounded-md border border-line px-4 py-3 sm:col-span-2">
              <dt className="text-label text-muted">Option de paiement disponible</dt>
              <dd className="mt-1 text-body font-semibold text-ink">
                {product.feasible_instalment.num_months} × {formatPrice(
                  product.feasible_instalment.monthly_amount,
                  product.best_offer?.currency ?? "TND",
                )} / mois — total {formatPrice(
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

function ScoreSection({
  score,
  breakdown,
  reasons,
}: {
  score: number | null;
  breakdown: ProductDetail["score_breakdown"];
  reasons: ProductDetail["reasons"];
}) {
  const criteria = breakdown
    ? [
        { key: "need_match", label: "Correspondance avec vos besoins", value: breakdown.need_match },
        { key: "payment_fit", label: "Adaptation aux paiements", value: breakdown.payment_fit },
        { key: "value_for_price", label: "Rapport qualité-prix", value: breakdown.value_for_price },
        { key: "budget_fit", label: "Adaptation au budget", value: breakdown.budget_fit },
      ]
    : [];

  return (
    <section className="rounded-lg border border-line bg-surface p-5 shadow-card sm:p-6">
      <h2 className="font-display text-heading-3 text-ink">Score BuyRight</h2>
      <p className="mt-3 font-display text-figure text-ink">
        {typeof score === "number" ? `${score}/100` : "Indisponible"}
      </p>
      <div className="mt-4 rounded-md bg-page p-4">
        <h3 className="text-label font-semibold text-ink">Détail du score</h3>
        {criteria.length ? (
          <dl className="mt-3 grid gap-3 sm:grid-cols-2">
            {criteria.map(({ key, label, value }) => (
              <div key={key} className="rounded-md border border-line bg-surface px-3 py-2">
                <dt className="text-small text-muted">{label}</dt>
                <dd className="mt-1 text-body font-semibold text-ink">
                  {typeof value === "number" ? `${value}/100` : "Indisponible"}
                </dd>
              </div>
            ))}
          </dl>
        ) : (
          <p className="mt-2 text-small leading-relaxed text-muted">
            La décomposition du score n’est pas disponible.
          </p>
        )}
      </div>
      <div className="mt-4">
        <h3 className="text-label font-semibold text-ink">Motifs de recommandation</h3>
        {reasons?.length ? (
          <ul className="mt-2 space-y-2 text-small leading-relaxed text-ink-secondary">
            {reasons.map((reason) => (
              <li key={reason.code}>{reason.text}</li>
            ))}
          </ul>
        ) : (
          <p className="mt-2 text-small text-muted">Aucun motif de score disponible.</p>
        )}
      </div>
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
            Offre retenue
          </span>
        ) : null}
      </div>
      <p className="mt-4 font-display text-heading-2 text-ink">
        {formatPrice(offer.price, offer.currency)}
      </p>
      {selected && shopUrl ? (
        <a
          href={shopUrl}
          target="_blank"
          rel="noopener noreferrer"
          className="mt-4 inline-flex min-h-11 w-full items-center justify-center rounded-md bg-primary px-5 text-body font-semibold text-on-primary transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus sm:w-auto"
        >
          Aller à la boutique
          <span className="sr-only"> {offer.shop.name}</span>
        </a>
      ) : selected ? (
        <p className="mt-3 text-small text-muted">Le lien vers cette offre est indisponible.</p>
      ) : null}
    </article>
  );
}

function ProductDetailView({ product }: { product: ProductDetail }) {
  const verdict = toVerdictStatus(product.verdict);

  return (
    <PageFrame>
      <Link href="/results" className="w-fit text-body font-semibold text-primary hover:underline">
        ← Retour aux résultats
      </Link>

      <header className="flex flex-col gap-3">
        <p className="text-label uppercase text-primary">Détail du produit</p>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div>
            {product.brand ? <p className="text-body text-muted">{product.brand}</p> : null}
            <h1 className="mt-1 font-display text-heading-1 text-ink">{product.name}</h1>
          </div>
          {verdict !== null ? (
            <VerdictBadge verdict={verdict} />
          ) : null}
        </div>
      </header>

      <div className="grid gap-5 lg:grid-cols-2 lg:items-start">
        <ProductImage product={product} />
        <div className="flex flex-col gap-5">
          <VerdictSection product={product} />
          <ScoreSection
            score={product.score}
            breakdown={product.score_breakdown}
            reasons={product.reasons}
          />
        </div>
      </div>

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
            <h2 className="font-display text-heading-3 text-ink">Offres des boutiques</h2>
            <p className="mt-1 text-small text-muted">
              Les disponibilités sont celles communiquées par les boutiques.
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
            Aucune offre n’est actuellement enregistrée pour ce produit.
          </p>
        )}
        {product.best_offer === null ? (
          <p className="mt-4 text-small text-muted">
            Aucune offre achetable n’a été retenue par BuyRight.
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
        <div aria-label="Chargement du produit" aria-busy="true" className="grid gap-5 lg:grid-cols-2">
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
        title={notFound ? "Produit introuvable" : "Impossible de charger ce produit"}
        message={
          notFound
            ? "Ce produit n’existe pas ou n’est plus disponible dans le catalogue."
            : "Les informations du produit ne sont pas disponibles pour le moment."
        }
        action={
          <div className="flex flex-col gap-3">
            {!notFound ? (
              <button
                type="button"
                onClick={() => void refetch()}
                className="inline-flex min-h-11 items-center justify-center rounded-md bg-primary px-5 text-body font-semibold text-on-primary transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
              >
                Réessayer
              </button>
            ) : null}
            <Link
              href="/results"
              className="inline-flex min-h-11 items-center justify-center rounded-md border border-line px-5 text-body font-semibold text-primary hover:bg-selected focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
            >
              Retour aux résultats
            </Link>
          </div>
        }
      />
    );
  }

  if (!data) {
    return (
      <PageMessage
        title="Produit introuvable"
        message="Aucune information n’a été retournée pour ce produit."
      />
    );
  }

  return <ProductDetailView product={data} />;
}
