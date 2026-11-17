"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";

import { FormAlert } from "@/components/auth/FormAlert";
import { InfoIcon } from "@/components/ui/icons";
import { getMyShops, getSupportedShops } from "@/lib/api/onboarding";

/*
 * First scan (design "01-first-scan"). The scan itself is a separate feature:
 * until it exists, this page lists the shops that will be scanned and says so
 * honestly, without a fake progress bar.
 */
export default function ScanPage() {
  const myShopsQuery = useQuery({ queryKey: ["onboarding", "my-shops"], queryFn: getMyShops });
  const shopsQuery = useQuery({ queryKey: ["catalog", "shops"], queryFn: getSupportedShops });

  const loading = myShopsQuery.isPending || shopsQuery.isPending;
  const failed = myShopsQuery.isError || shopsQuery.isError;
  const selectedIds = new Set(myShopsQuery.data?.shop_ids ?? []);
  const shops = (shopsQuery.data ?? []).filter((shop) => selectedIds.has(shop.id));

  return (
    <main className="flex min-h-screen justify-center bg-page px-4 py-10 sm:px-6">
      <section className="w-full max-w-3xl rounded-lg border border-line bg-surface p-6 shadow-card sm:p-10">
        <h1 className="font-display text-heading-1 text-ink">Scanning your shops</h1>
        <p className="mt-2 text-body text-ink-secondary">
          We&apos;ll look through these shops for products that fit your budget.
        </p>

        <div className="mt-8 flex flex-col gap-4">
          {loading ? <p className="text-body text-muted">Loading your shops…</p> : null}

          {failed ? (
            <div className="flex flex-col items-start gap-3">
              <FormAlert message="We couldn't load your shops." />
              <button
                type="button"
                onClick={() => {
                  void myShopsQuery.refetch();
                  void shopsQuery.refetch();
                }}
                className="text-body font-semibold text-primary hover:underline"
              >
                Try again
              </button>
            </div>
          ) : null}

          {!loading && !failed && shops.length === 0 ? (
            <p className="text-body text-muted">
              You haven&apos;t picked any shops yet. Add some so we know where to look.
            </p>
          ) : null}

          {shops.map((shop) => (
            <div
              key={shop.id}
              className="flex items-center gap-4 rounded-md border border-line bg-surface px-5 py-4"
            >
              <span aria-hidden="true" className="size-9 shrink-0 rounded-pill border-2 border-dashed border-muted" />
              <div className="flex-1">
                <p className="text-body font-semibold text-ink">{shop.name}</p>
                <p className="text-small text-muted">Waiting to start</p>
              </div>
              <span className="text-small text-muted">Next</span>
            </div>
          ))}
        </div>

        <div className="mt-8 flex items-start gap-4 rounded-md bg-selected px-5 py-4">
          <InfoIcon className="mt-0.5 size-6 shrink-0 text-focus" />
          <p className="text-small text-ink-secondary">
            Automatic scanning is coming soon. You can leave this page: your shops and preferences
            are saved, and we&apos;ll use them as soon as scanning is available.
          </p>
        </div>

        <div className="mt-8 flex flex-col gap-3 sm:flex-row sm:justify-between">
          <Link
            href="/onboarding?step=4"
            className="inline-flex h-12 items-center justify-center rounded-md border border-primary-hover px-8 text-body font-semibold text-primary-hover hover:bg-selected"
          >
            Edit my shops
          </Link>
          <Link
            href="/"
            className="inline-flex h-12 items-center justify-center rounded-md bg-primary-hover px-8 text-body font-semibold text-on-primary hover:bg-ink"
          >
            Go to home
          </Link>
        </div>
      </section>
    </main>
  );
}