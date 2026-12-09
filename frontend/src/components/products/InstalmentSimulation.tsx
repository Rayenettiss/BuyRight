import type { ProductDetail } from "@/types/products";
import { formatDt } from "@/lib/budget/format";

type Plan = ProductDetail["instalment_simulation"][number];

const BLOCKED_TEXT: Record<string, string> = {
  max_instalment_not_set: "Set your largest accepted instalment in Settings",
  max_instalment: "Above your largest accepted instalment",
  available: "More than you can spend now",
  monthly_limit: "Above what is left of your monthly limit",
  remainder: "More than what is left each month",
};

function shortDate(value: string): string {
  const [year, month, day] = value.split("-").map(Number);
  // A local date: new Date("YYYY-MM-DD") is UTC and can show the day before.
  return new Date(year, month - 1, day).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function status(plan: Plan): string {
  if (plan.fits) return "Fits your budget rules";
  return BLOCKED_TEXT[plan.blocked_by ?? ""] ?? "Does not fit your budget rules";
}

export function InstalmentSimulation({ plans }: { plans: Plan[] }) {
  return (
    <section className="rounded-lg border border-line bg-surface p-5 shadow-card sm:p-6">
      <h2 className="font-display text-heading-3 text-ink">Pay in instalments (simulation)</h2>
      <ul className="mt-4 grid gap-3 sm:grid-cols-3">
        {plans.map((plan) => (
          <li
            key={plan.months}
            className={`rounded-md border px-3 py-3 text-small ${
              plan.fits ? "border-signal-fits bg-signal-fits-tint text-ink" : "border-line text-muted"
            }`}
          >
            <span className="block text-body font-semibold">
              {plan.months} × {formatDt(plan.monthly_amount)}
            </span>
            <span className="block">Total {formatDt(plan.total)}</span>
            <span className="block">Last payment {shortDate(plan.last_payment_on)}</span>
            <span className="mt-1 block font-semibold">{status(plan)}</span>
          </li>
        ))}
      </ul>
      <p className="mt-3 text-small text-muted">
        A simulation: the shop must offer this plan. Each instalment counts against your monthly
        limit in the month it is paid.
      </p>
    </section>
  );
}
