import { formatDt } from "@/lib/budget/format";

/** The parts of GET /me/financial-summary that say what can be spent now. */
export interface SpendSummary {
  available: string;
  spendable_now: string;
  spendable_reason: string;
  monthly_purchase_remaining: string | null;
  limit_resets_on: string | null;
}

export interface SpendLine {
  /** Short title: "You can spend", "Monthly limit reached"... */
  label: string;
  amount: string;
  /** Why this amount, in a few words (null when nothing to add). */
  detail: string | null;
  /** Red: nothing can be spent because of the money itself (rule 6). */
  warn: boolean;
}

function resetDay(iso: string | null): string {
  if (!iso) return "next month";
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "long" });
}

/**
 * What one purchase can cost today and still fit: the smaller of the money
 * available and what is left of the monthly limit (rules 2, 4, 10) — the same
 * rule as the verdict badges, so the header never contradicts them.
 */
export function spendLine(summary: SpendSummary): SpendLine {
  const amount = formatDt(summary.spendable_now);
  switch (summary.spendable_reason) {
    case "monthly_limit":
      return {
        label: "You can spend this month",
        amount,
        detail: `Monthly limit · ${formatDt(summary.available)} in your wallet`,
        warn: false,
      };
    case "limit_reached":
      return {
        label: "Monthly limit reached",
        amount,
        detail: `Resets on ${resetDay(summary.limit_resets_on)}`,
        warn: false,
      };
    case "no_remainder":
      // Kept for API compatibility: now means the % limit rounds to 0 DT.
      return {
        label: "You can spend",
        amount,
        detail: "Too little money available for your % limit",
        warn: true,
      };
    case "negative_available":
      return {
        label: "You can spend",
        amount,
        detail: "Your savings and instalments use all your money",
        warn: true,
      };
    default:
      return {
        label: summary.monthly_purchase_remaining !== null ? "You can spend" : "Available to spend",
        amount,
        detail:
          summary.monthly_purchase_remaining !== null
            ? `Limit ${formatDt(summary.monthly_purchase_remaining)} left this month`
            : null,
        warn: false,
      };
  }
}
