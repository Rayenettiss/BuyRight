"use client";

import Image from "next/image";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";

import { PageContainer, PageHeader, PRIMARY_LINK, SECONDARY_LINK } from "@/components/app/PageContainer";
import { formatPrice } from "@/components/products/ProductCard";
import { VERDICT_LABELS, VerdictBadge } from "@/components/products/VerdictBadge";
import { Button } from "@/components/ui/Button";
import { HeartIcon } from "@/components/ui/icons";
import { getWishlist, wishlistQueryKeys, type WishlistItem } from "@/lib/api/wishlist";
import { formatSearchDate } from "@/lib/search/format";
import { useToggleSaved } from "@/lib/wishlist/useWishlist";
import { toVerdictStatus, VERDICT_STATUSES, type VerdictStatus } from "@/types/products";

type Filter = VerdictStatus | "unavailable" | "all";

function matches(item: WishlistItem, filter: Filter): boolean {
  if (filter === "all") return true;
  if (filter === "unavailable") return !item.available;
  return item.available && toVerdictStatus(item.verdict) === filter;
}

function safeShopUrl(value: string | null): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return url.protocol === "http:" || url.protocol === "https:" ? url.toString() : null;
  } catch {
    return null;
  }
}

/** Rule: a saved product keeps its price, and the user is told when it changed. */
function PriceNotice({ item }: { item: WishlistItem }) {
  if (!item.price_changed || item.price_change === null || item.saved_price === null) return null;
  const change = Number(item.price_change);
  if (!Number.isFinite(change) || change === 0) return null;
  const currency = item.currency ?? "TND";
  const cheaper = change < 0;
  const amount = formatPrice(String(Math.abs(change)), currency);
  return (
    <p
      role="status"
      className={`rounded-md px-3 py-2 text-small font-semibold ${
        cheaper ? "bg-signal-fits-tint text-signal-fits" : "bg-signal-over-tint text-signal-over"
      }`}
    >
      {cheaper ? `Price dropped by ${amount}` : `Price went up by ${amount}`} since you saved it (was{" "}
      {formatPrice(item.saved_price, currency)})
    </p>
  );
}

function ItemCard({ item, showVerdict }: { item: WishlistItem; showVerdict: boolean }) {
  const [imageFailed, setImageFailed] = useState(false);
  const toggle = useToggleSaved();
  const shopUrl = item.available ? safeShopUrl(item.product_url) : null;
  const verdict = toVerdictStatus(item.verdict);
  const reasons = item.reasons.length > 0 ? item.reasons.slice(0, 2).map((reason) => reason.text) : [item.reason];
  const removing = toggle.isPending;

  return (
    <li
      className={`flex flex-col gap-4 rounded-lg border border-line bg-surface p-4 shadow-card sm:flex-row sm:p-5 ${
        item.available ? "" : "opacity-80"
      }`}
    >
      <Link
        href={`/products/${item.product_id}`}
        aria-hidden="true"
        tabIndex={-1}
        className="relative aspect-[2/1] w-full shrink-0 overflow-hidden rounded-md bg-card sm:aspect-square sm:w-32"
      >
        {item.image_url && !imageFailed ? (
          <Image
            src={item.image_url}
            alt=""
            fill
            sizes="(max-width: 640px) 100vw, 128px"
            unoptimized
            onError={() => setImageFailed(true)}
            className="object-contain p-3"
          />
        ) : null}
      </Link>

      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="text-small text-muted">
              {[item.brand, item.shop_name].filter(Boolean).join(" · ") || "Saved product"}
            </p>
            <h2 className="line-clamp-2 text-heading-3 text-ink">
              <Link
                href={`/products/${item.product_id}`}
                className="hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
              >
                {item.name}
              </Link>
            </h2>
          </div>
          {item.available ? (
            showVerdict ? <VerdictBadge verdict={verdict} /> : null
          ) : (
            <span className="inline-flex min-h-7 items-center rounded-pill bg-card px-3 py-1 text-label text-muted">
              Unavailable
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <p className="font-display text-figure tabular-nums text-ink">
            {item.price !== null && item.currency
              ? formatPrice(item.price, item.currency)
              : item.saved_price !== null
                ? formatPrice(item.saved_price, item.currency ?? "TND")
                : "Price unavailable"}
          </p>
          <p className="text-small text-muted">Saved {formatSearchDate(item.saved_at).toLowerCase()}</p>
        </div>

        {item.available ? (
          <PriceNotice item={item} />
        ) : (
          <p className="text-small text-muted">
            No shop sells it right now. We keep it here, with the price it had when you saved it.
          </p>
        )}

        {showVerdict && item.available ? (
          <ul className="flex flex-col gap-1 border-t border-line pt-2">
            {reasons.map((text) => (
              <li key={text} className="text-small text-ink-secondary">
                {text}
              </li>
            ))}
          </ul>
        ) : null}

        <div className="mt-1 flex flex-wrap items-center gap-3">
          {shopUrl ? (
            <a
              href={shopUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex min-h-11 items-center justify-center rounded-md bg-primary px-5 text-body font-semibold text-on-primary transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
            >
              Go to the shop
              {item.shop_name ? <span className="sr-only"> {item.shop_name}</span> : null}
            </a>
          ) : null}
          <button
            type="button"
            onClick={() => toggle.mutate({ productId: item.product_id, save: false })}
            disabled={removing}
            className="inline-flex min-h-11 items-center gap-2 rounded-md px-3 text-body font-semibold text-ink-secondary transition-colors hover:bg-page hover:text-signal-over disabled:opacity-60"
          >
            <HeartIcon className="size-5" fill="currentColor" />
            {removing ? "Removing…" : "Remove"}
            <span className="sr-only"> {item.name} from your wishlist</span>
          </button>
          {toggle.isError ? (
            <span role="alert" className="text-small text-signal-over">
              Could not remove it. Try again.
            </span>
          ) : null}
        </div>
      </div>
    </li>
  );
}

function MessageState({ title, message, children }: { title: string; message: string; children?: ReactNode }) {
  return (
    <section className="rounded-lg border border-line bg-surface px-6 py-12 text-center">
      <h2 className="font-display text-heading-3 text-ink">{title}</h2>
      <p className="mx-auto mt-2 max-w-lg text-body text-muted">{message}</p>
      {children ? <div className="mt-6 flex flex-wrap justify-center gap-3">{children}</div> : null}
    </section>
  );
}

/** /wishlist (M6-11): saved products, how to buy them and why they suit the user. */
export function WishlistClient() {
  const [filter, setFilter] = useState<Filter>("all");
  const wishlistQuery = useQuery({ queryKey: wishlistQueryKeys.list, queryFn: getWishlist });

  const data = wishlistQuery.data;
  const items = data?.items ?? [];
  const showVerdict = data?.has_budget ?? true;
  const count = (value: Filter) => items.filter((item) => matches(item, value)).length;
  const filters: Filter[] = [
    "all",
    ...(showVerdict ? VERDICT_STATUSES : []),
    ...(items.some((item) => !item.available) ? (["unavailable"] as const) : []),
  ];
  // A filter can disappear (last unavailable item removed): fall back to All.
  const activeFilter = filters.includes(filter) ? filter : "all";
  const shown = items.filter((item) => matches(item, activeFilter));

  return (
    <PageContainer>
      <PageHeader
        title="Wishlist"
        description="Products you saved, with their verdict kept up to date."
        actions={
          items.length > 0 ? (
            <Link href="/search" className={SECONDARY_LINK}>
              Find more products
            </Link>
          ) : undefined
        }
      />

      {wishlistQuery.isLoading ? (
        <div aria-busy="true" aria-label="Loading your wishlist" className="space-y-4">
          {Array.from({ length: 3 }, (_, index) => (
            <div key={index} className="h-40 animate-pulse rounded-lg bg-card" />
          ))}
        </div>
      ) : null}

      {wishlistQuery.isError && !data ? (
        <MessageState title={"We couldn\u2019t load your wishlist"} message="Try again in a moment.">
          <Button className="max-w-xs" onClick={() => void wishlistQuery.refetch()}>
            Try again
          </Button>
        </MessageState>
      ) : null}

      {data && items.length === 0 ? (
        <MessageState
          title="Your wishlist is empty"
          message="Tap the heart on any product to save it here. You'll see if its price changes and whether it still fits your budget."
        >
          <Link href="/" className={PRIMARY_LINK}>
            Discover products
          </Link>
          <Link href="/search" className={SECONDARY_LINK}>
            Search
          </Link>
        </MessageState>
      ) : null}

      {items.length > 0 ? (
        <>
          <div role="group" aria-label="Filter your wishlist" className="flex flex-wrap gap-2">
            {filters.map((value) => {
              const selected = activeFilter === value;
              const label =
                value === "all" ? "All" : value === "unavailable" ? "Unavailable" : VERDICT_LABELS[value];
              return (
                <button
                  key={value}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => setFilter(value)}
                  className={`min-h-10 rounded-pill border px-4 text-small font-semibold transition-colors ${
                    selected ? "border-ink bg-selected text-ink" : "border-line bg-surface text-ink-secondary hover:bg-page"
                  }`}
                >
                  {label} <span className="text-muted">({count(value)})</span>
                </button>
              );
            })}
          </div>

          {shown.length === 0 ? (
            <MessageState title="Nothing here" message="No saved product matches this filter." />
          ) : (
            <ul className="flex flex-col gap-4">
              {shown.map((item) => (
                <ItemCard key={item.id} item={item} showVerdict={showVerdict} />
              ))}
            </ul>
          )}
        </>
      ) : null}
    </PageContainer>
  );
}
