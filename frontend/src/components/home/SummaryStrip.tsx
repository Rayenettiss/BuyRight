import Link from "next/link";
import type { ReactNode } from "react";

import { VERDICT_LABELS } from "@/components/products/VerdictBadge";
import { formatDt } from "@/lib/dashboard";
import type { ProductVerdictCounts } from "@/lib/api/products";

function Tile({ label, children, tint }: { label: string; children: ReactNode; tint?: string }) {
  return (
    <div className={`flex min-w-0 flex-col gap-1 rounded-lg border border-line p-4 shadow-card ${tint ?? "bg-surface"}`}>
      <p className="text-small text-ink-secondary">{label}</p>
      <p className="font-display text-heading-2 text-ink">{children}</p>
    </div>
  );
}

interface SummaryStripProps {
  available: string | number | undefined;
  counts: ProductVerdictCounts | undefined;
  /** Products found, from an unfiltered call. */
  total: number;
  hasBudget: boolean;
}

/** Available to spend, products found and a count per verdict. */
export function SummaryStrip({ available, counts, total, hasBudget }: SummaryStripProps) {
  return (
    <section aria-label="Summary" className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-5">
      <Tile label="Available to spend">
        {hasBudget && available !== undefined ? (
          formatDt(available)
        ) : (
          <Link href="/onboarding?step=3" className="text-body font-semibold text-primary hover:underline">
            Set your budget
          </Link>
        )}
      </Tile>
      <Tile label="Products found">{total}</Tile>
      {hasBudget ? (
        <>
          <Tile label={VERDICT_LABELS.fits} tint="bg-signal-fits-tint">
            {counts?.fits ?? "-"}
          </Tile>
          <Tile label={VERDICT_LABELS.stretch} tint="bg-signal-stretch-tint">
            {counts?.stretch ?? "-"}
          </Tile>
          <Tile label={VERDICT_LABELS.over} tint="bg-signal-over-tint">
            {counts?.over ?? "-"}
          </Tile>
        </>
      ) : null}
    </section>
  );
}
