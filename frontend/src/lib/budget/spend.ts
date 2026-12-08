import { formatDt } from "@/lib/budget/format";

export type SpendReason = "available" | "monthly_limit" | "limit_reached" | "no_remainder" | "negative_available";
export type SpendTone = "normal" | "warn" | "danger";

/** The parts of GET /me/financial-summary that say what can be spent now. */
export interface SpendSummary {
  available: string;
  spendable_now: string;
  spendable_reason: SpendReason;
  monthly_purchase_limit: string | null;
  monthly_purchase_remaining: string | null;
  monthly_limit_mode: "off" | "fixed" | "percent";
  monthly_limit_percent: string | null;
  limit_resets_on: string | null;
}

export interface SpendRow {
  label: string;
  value: string;
  note: string | null;
  tone: SpendTone;
}

export interface SpendView {
  label: "Can spend now";
  amount: string;
  tone: SpendTone;
  /** Why this amount, in one line. */
  reason: string;
  rows: SpendRow[];
}

function resetDay(iso: string | null): string {
  if (!iso) return "next month";
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "long" });
}

const TONE: Record<SpendReason, SpendTone> = {
  available: "normal",
  monthly_limit: "normal",
  limit_reached: "warn",
  no_remainder: "warn",
  negative_available: "danger",
};

function reasonLine(s: SpendSummary): string {
  switch (s.spendable_reason) {
    case "monthly_limit":
      return "Limited by your monthly limit";
    case "limit_reached":
      return `Monthly limit reached — resets on ${resetDay(s.limit_resets_on)}`;
    case "no_remainder":
      return "Too little money available for your % limit";
    case "negative_available":
      return "Your savings and instalments use all your money";
    default:
      return s.monthly_purchase_limit === null
        ? "Your full available money"
        : "Your available money, within your monthly limit";
  }
}

function limitRow(s: SpendSummary): SpendRow {
  if (s.monthly_purchase_limit === null) {
    return { label: "Monthly limit", value: "Off", note: "No monthly limit", tone: "normal" };
  }
  const share =
    s.monthly_limit_mode === "percent" && s.monthly_limit_percent
      ? ` (${Number(s.monthly_limit_percent)}% of your money)`
      : "";
  return {
    label: "Monthly limit left",
    // The API reports a negative remainder once the limit is exceeded; show 0.
    value: formatDt(Math.max(0, Number(s.monthly_purchase_remaining ?? 0))),
    note: `of ${formatDt(s.monthly_purchase_limit)}${share}, resets on ${resetDay(s.limit_resets_on)}`,
    tone: s.spendable_reason === "limit_reached" || s.spendable_reason === "no_remainder" ? "warn" : "normal",
  };
}

/**
 * What one purchase can cost today and still fit: the smaller of the money
 * available and what is left of the monthly limit (rules 2, 4, 10) — the same
 * rule as the verdict badges, so the header never contradicts them.
 */
export function spendView(s: SpendSummary): SpendView {
  return {
    label: "Can spend now",
    amount: formatDt(s.spendable_now),
    tone: TONE[s.spendable_reason] ?? "normal",
    reason: reasonLine(s),
    rows: [
      {
        label: "Available to spend",
        value: formatDt(s.available),
        note: "Wallet minus savings and instalments due before payday",
        tone: s.spendable_reason === "negative_available" ? "danger" : "normal",
      },
      limitRow(s),
    ],
  };
}

export const TONE_TEXT: Record<SpendTone, string> = {
  normal: "text-ink",
  warn: "text-(--color-signal-stretch-text)",
  danger: "text-signal-over",
};
