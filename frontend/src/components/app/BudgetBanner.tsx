"use client";

import Link from "next/link";
import { useState } from "react";

import { XIcon } from "@/components/ui/icons";
import { formatDt } from "@/lib/budget/format";

const DISMISS_KEY = "buyright:budget-banner-dismissed";

function wasDismissed(): boolean {
  try {
    return sessionStorage.getItem(DISMISS_KEY) === "1";
  } catch {
    return false;
  }
}

interface BudgetBannerProps {
  /** Money and budget screens saved (rule 20). */
  hasVerdicts: boolean;
  /** "available" from GET /me/financial-summary, when it is loaded. */
  available: string | undefined;
  /** negative_available_warning from the summary (rule 6). */
  negative: boolean;
  /** Where to set or fix the budget. */
  budgetHref: string;
}

/**
 * Shown on every page of the app, under the header, when the budget stops
 * verdicts from meaning anything:
 * - rule 20, no budget: products are shown without a verdict;
 * - rule 6, negative available amount: every product is Over budget.
 * The rule 20 banner can be closed for the session; the rule 6 one cannot.
 */
export function BudgetBanner({ hasVerdicts, available, negative, budgetHref }: BudgetBannerProps) {
  const [dismissed, setDismissed] = useState(wasDismissed);

  if (!hasVerdicts) {
    if (dismissed) return null;
    return (
      <div className="border-b border-line bg-selected">
        <div className="mx-auto flex w-full max-w-6xl items-start gap-3 px-4 py-3 md:items-center md:px-8">
          <p className="min-w-0 flex-1 text-small text-ink md:text-body">
            <strong className="font-semibold">Set your budget to see what you can afford.</strong>{" "}
            Until then, products are shown without a verdict.
          </p>
          <Link href={budgetHref} className="shrink-0 text-small font-semibold text-primary hover:underline md:text-body">
            Set your budget
          </Link>
          <button
            type="button"
            onClick={() => {
              try {
                sessionStorage.setItem(DISMISS_KEY, "1");
              } catch {
                // Storage can be unavailable; closing still works for this page view.
              }
              setDismissed(true);
            }}
            aria-label="Hide this message"
            className="shrink-0 rounded-sm p-1 text-ink-secondary hover:bg-surface"
          >
            <XIcon className="size-4" />
          </button>
        </div>
      </div>
    );
  }

  if (negative && available !== undefined) {
    return (
      <div role="alert" className="border-b border-signal-over bg-signal-over-tint">
        <div className="mx-auto flex w-full max-w-6xl flex-col gap-2 px-4 py-3 sm:flex-row sm:items-center sm:gap-3 md:px-8">
          <p className="min-w-0 flex-1 text-small text-ink md:text-body">
            <strong className="font-semibold">You have {formatDt(available)} available.</strong>{" "}
            Your savings and the instalments due before payday are more than your wallet, so every product is Over budget.
          </p>
          <Link href={budgetHref} className="shrink-0 text-small font-semibold text-primary hover:underline md:text-body">
            Review my budget
          </Link>
        </div>
      </div>
    );
  }

  return null;
}
