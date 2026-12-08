"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { ProductCard } from "@/components/products/ProductCard";
import { getProducts, productQueryKeys, type ProductListParams } from "@/lib/api/products";
import type { LiveProduct, StreamConnection } from "@/lib/scan/useJobStream";
import type { ProductListItem } from "@/types/products";

const PARAMS: ProductListParams = { page: 1, page_size: 12, sort: "newest" };
const MAX_SHOWN = 12;
const MIN_SLOTS = 8;
const REFETCH_EVERY_MS = 3000;
const NEW_BADGE_MS = 5000;

/** A saved product the verdict query has not returned yet: same card, no verdict. */
function toListItem(p: LiveProduct): ProductListItem {
  return {
    id: p.product_id,
    name: p.name,
    brand: null,
    category_id: 0,
    image_url: p.image_url,
    price: p.price ?? "",
    currency: p.currency,
    offer_id: 0,
    product_url: "",
    availability: "",
    shop: { id: 0, name: p.shop_name, slug: "", base_url: "", domain: "", is_active: true },
    offers_count: 1,
    verdict: null,
    reason: "",
    blocker: null,
    score: null,
    score_breakdown: null,
    reasons: [],
    last_seen_at: null,
    price_stale: false,
  } as ProductListItem;
}

function SkeletonSlot() {
  return (
    <div aria-hidden="true" className="h-[27rem] overflow-hidden rounded-lg border border-line bg-surface">
      <div className="aspect-[2/1] animate-pulse bg-card motion-reduce:animate-none" />
      <div className="space-y-3 p-5">
        <div className="h-4 w-1/3 animate-pulse rounded-sm bg-card motion-reduce:animate-none" />
        <div className="h-6 w-4/5 animate-pulse rounded-sm bg-card motion-reduce:animate-none" />
        <div className="h-7 w-2/5 animate-pulse rounded-sm bg-card motion-reduce:animate-none" />
      </div>
    </div>
  );
}

/**
 * Products as the scan saves them. The WebSocket gives name, price and shop at
 * once; the verdict and score come from GET /products?sort=newest, refetched at
 * most every 3 s while products arrive (and every 3 s while polling).
 */
export function LiveFinds({
  products,
  connection,
  active,
  hasBudget = true,
}: {
  products: LiveProduct[];
  connection: StreamConnection;
  /** The scan is still running: keep skeleton slots. */
  active: boolean;
  hasBudget?: boolean;
}) {
  const list = useQuery({
    queryKey: productQueryKeys.list(PARAMS),
    queryFn: () => getProducts(PARAMS),
    refetchInterval: active && connection === "polling" ? REFETCH_EVERY_MS : false,
  });
  const { refetch } = list;

  // Refetch verdicts when products arrive, at most once every 3 s.
  const latestId = products[0]?.product_id ?? null;
  const lastFetch = useRef(0);
  useEffect(() => {
    if (latestId === null) return;
    const wait = Math.max(REFETCH_EVERY_MS - (Date.now() - lastFetch.current), 0);
    const timer = setTimeout(() => {
      lastFetch.current = Date.now();
      void refetch();
    }, wait);
    return () => clearTimeout(timer);
  }, [latestId, products.length, refetch]);

  // Back online after a reconnect: fill what was missed.
  useEffect(() => {
    if (connection === "live") void refetch();
  }, [connection, refetch]);

  // Re-render every second while products arrive so "New" badges expire.
  const [now, setNow] = useState(() => Date.now());
  const hasArrivals = products.length > 0;
  useEffect(() => {
    if (!hasArrivals) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [hasArrivals]);

  const cards = useMemo(() => {
    const fetched = new Map((list.data?.items ?? []).map((item) => [item.id, item]));
    const arrived = new Map(products.map((p) => [p.product_id, p]));
    const shown: { item: ProductListItem; receivedAt: number | null }[] = [];
    for (const p of products) {
      shown.push({ item: fetched.get(p.product_id) ?? toListItem(p), receivedAt: p.receivedAt });
    }
    for (const item of list.data?.items ?? []) {
      if (!arrived.has(item.id)) shown.push({ item, receivedAt: null });
    }
    return shown.slice(0, MAX_SHOWN);
  }, [list.data, products]);

  const slots = active ? Math.max(MIN_SLOTS, cards.length) : cards.length;
  if (slots === 0) return null;
  const budget = hasBudget && (list.data?.has_budget ?? true);

  return (
    <section aria-labelledby="live-finds" className="flex flex-col gap-4">
      <div className="flex items-end justify-between gap-3">
        <h2 id="live-finds" className="font-display text-heading-3 text-ink">
          {active ? "Live finds" : "Latest finds"}
        </h2>
        <Link href="/results" className="text-body font-semibold text-primary hover:underline">
          See all results
        </Link>
      </div>
      <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
        {cards.map(({ item, receivedAt }) => {
          const isNew = receivedAt !== null && now - receivedAt < NEW_BADGE_MS;
          return (
            <div
              key={item.id}
              className={`relative h-[27rem] ${receivedAt !== null ? "live-card-in" : ""}`}
            >
              <ProductCard product={item} showVerdict={budget} reserveReason />
              {isNew ? (
                <span className="pointer-events-none absolute left-3 top-3 rounded-pill bg-primary px-3 py-1 text-label text-on-primary">
                  New
                </span>
              ) : null}
            </div>
          );
        })}
        {Array.from({ length: Math.max(slots - cards.length, 0) }, (_, index) => (
          <div key={`slot-${index}`} className={index >= 2 ? "max-sm:hidden" : undefined}>
            <SkeletonSlot />
          </div>
        ))}
      </div>
    </section>
  );
}
