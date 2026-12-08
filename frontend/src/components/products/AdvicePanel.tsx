"use client";

import Image from "next/image";
import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { formatPrice } from "@/components/products/ProductCard";
import { VerdictBadge } from "@/components/products/VerdictBadge";
import {
  getProductAdvice,
  type AdviceAlternative,
  type AdviceFact,
} from "@/lib/api/products";
import { toVerdictStatus } from "@/types/products";

const KIND_LABELS: Record<string, string> = {
  same_price: "Similar price, better fit",
  cheaper_fit: "Fits your budget today",
  upgrade: "Upgrade",
};

const SPEC_LABELS: Record<string, string> = {
  ram_gb: "RAM (GB)",
  storage: "Storage",
  processor: "Processor",
  gpu: "Graphics",
};

function specLabel(name: string): string {
  return SPEC_LABELS[name] ?? name.replace(/[_-]+/g, " ");
}

function priceDifference(alternative: AdviceAlternative): string | null {
  const amount = Number(alternative.price_difference);
  if (!Number.isFinite(amount) || amount === 0) return null;
  const formatted = formatPrice(String(Math.abs(amount)), alternative.product.currency);
  return amount > 0 ? `+${formatted}` : `−${formatted}`;
}

function FactList({ facts, explanation }: { facts: AdviceFact[]; explanation: string }) {
  const plans = facts.filter((fact) => fact.code === "instalment_plan");
  // A fact the paragraph already says word for word (template wording) is not repeated.
  const others = facts.filter(
    (fact) =>
      fact.code !== "instalment_plan" && fact.code !== "no_budget" && !explanation.includes(fact.text),
  );

  return (
    <div className="mt-4 flex flex-col gap-3">
      {others.length > 0 ? (
        <ul className="flex flex-col gap-2">
          {others.map((fact) => (
            <li key={fact.code} className="rounded-md bg-page p-3 text-small leading-relaxed text-ink-secondary">
              {fact.text}
            </li>
          ))}
        </ul>
      ) : null}
      {plans.length > 0 ? (
        <div className="rounded-md bg-page p-3">
          <h3 className="text-label font-semibold text-ink">Instalments, if the shop offers them</h3>
          <ul className="mt-2 grid gap-2 sm:grid-cols-3">
            {plans.map((plan) => (
              <li
                key={plan.months}
                className={`rounded-md border px-3 py-2 text-small ${
                  plan.fits ? "border-signal-fits bg-signal-fits-tint text-ink" : "border-line text-muted"
                }`}
              >
                <span className="font-semibold">
                  {plan.months} × {formatPrice(String(plan.amount ?? ""), "TND")}
                </span>
                <span className="block">{plan.fits ? "Within your limit" : "Above your limit"}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

function AlternativeCard({ alternative }: { alternative: AdviceAlternative }) {
  const { product } = alternative;
  const [imageFailed, setImageFailed] = useState(false);
  const difference = priceDifference(alternative);

  return (
    <article className="relative flex flex-col gap-3 rounded-lg border border-line bg-surface p-4 transition-shadow focus-within:shadow-raised hover:shadow-raised">
      <div className="flex items-start gap-3">
        <div className="relative size-16 shrink-0 overflow-hidden rounded-md bg-card">
          {product.image_url && !imageFailed ? (
            <Image
              src={product.image_url}
              alt=""
              fill
              sizes="64px"
              unoptimized
              onError={() => setImageFailed(true)}
              className="object-contain p-1"
            />
          ) : null}
        </div>
        <div className="min-w-0">
          <p className="text-label text-muted">
            {KIND_LABELS[alternative.kind] ?? alternative.kind}
            {difference ? ` · ${difference}` : ""}
          </p>
          <h3 className="line-clamp-2 text-body font-semibold text-ink">
            <Link
              href={`/products/${product.id}`}
              className="after:absolute after:inset-0 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
            >
              {product.name}
            </Link>
          </h3>
          <p className="text-small text-muted">
            {formatPrice(product.price, product.currency)} at {product.shop.name}
          </p>
        </div>
      </div>
      <VerdictBadge verdict={toVerdictStatus(product.verdict)} className="w-fit" />
      {alternative.spec_differences.length > 0 ? (
        <dl className="grid gap-1 text-small">
          {alternative.spec_differences.map((diff) => (
            <div key={diff.name} className="flex flex-wrap gap-x-2">
              <dt className="text-muted">{specLabel(diff.name)}:</dt>
              <dd className="text-ink">
                {diff.this ?? "not provided"} → <span className="font-semibold">{diff.other ?? "not provided"}</span>
              </dd>
            </div>
          ))}
        </dl>
      ) : null}
    </article>
  );
}

/**
 * "What you can do": the verdict's options (payday, instalments, saving) and
 * better products nearby. Computed by rules on the server; the paragraph is
 * worded by AI from those facts, or by a fixed template.
 */
export function AdvicePanel({ productId }: { productId: number }) {
  const advice = useQuery({
    queryKey: ["product-advice", productId],
    queryFn: () => getProductAdvice(productId),
  });

  if (advice.isPending) {
    return (
      <section aria-busy="true" aria-label="Loading advice" className="rounded-lg border border-line bg-surface p-5 shadow-card sm:p-6">
        <div className="h-6 w-48 animate-pulse rounded-sm bg-card" />
        <div className="mt-4 h-16 animate-pulse rounded-md bg-card" />
        <div className="mt-3 h-24 animate-pulse rounded-md bg-card" />
      </section>
    );
  }

  if (advice.isError) {
    return (
      <section className="rounded-lg border border-line bg-surface p-5 text-small text-muted shadow-card sm:p-6">
        Advice is not available right now.{" "}
        <button type="button" onClick={() => void advice.refetch()} className="font-semibold text-primary hover:underline">
          Try again
        </button>
      </section>
    );
  }

  const { explanation, explanation_source: source, facts, alternatives } = advice.data;

  return (
    <section aria-labelledby="advice-title" className="rounded-lg border border-line bg-surface p-5 shadow-card sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="advice-title" className="font-display text-heading-3 text-ink">
          What you can do
        </h2>
        {source === "ai" ? (
          <span className="rounded-pill bg-card px-3 py-1 text-label text-muted">Written by AI from your numbers</span>
        ) : null}
      </div>
      <p className="mt-3 text-body leading-relaxed text-ink-secondary">{explanation}</p>

      <FactList facts={facts} explanation={explanation} />

      {alternatives.length > 0 ? (
        <div className="mt-5">
          <h3 className="text-label font-semibold text-ink">Other options for you</h3>
          <div className="mt-3 grid gap-3 md:grid-cols-2 xl:grid-cols-3">
            {alternatives.map((alternative) => (
              <AlternativeCard key={`${alternative.kind}-${alternative.product.id}`} alternative={alternative} />
            ))}
          </div>
        </div>
      ) : null}
    </section>
  );
}
