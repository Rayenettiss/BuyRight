/** API money ("1500.000", 1500, null) -> input text ("1500", ""). */
export function toInput(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "";
  const number = Number(value);
  return Number.isFinite(number) ? String(number) : "";
}

/** Any amount-like value -> number, 0 when empty or invalid. */
export function toNumber(value: unknown): number {
  const number = Number(value);
  return Number.isFinite(number) ? number : 0;
}

/** 1500 -> "1,500 DT" */
export function formatDT(value: number): string {
  return `${value.toLocaleString("en-US", { maximumFractionDigits: 3 })} DT`;
}

/** 1 -> "1st", 22 -> "22nd", 27 -> "27th" */
export function ordinal(day: number): string {
  const teen = day % 100 >= 11 && day % 100 <= 13;
  const suffix = teen ? "th" : ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[day % 10] ?? "th";
  return `${day}${suffix}`;
}

export const DAYS_OF_MONTH = Array.from({ length: 31 }, (_, index) => index + 1);

/** Next date the payday falls on, from today (clamped to short months). */
export function nextPayday(day: number, today = new Date()): Date {
  const clamp = (year: number, month: number) =>
    new Date(year, month, Math.min(day, new Date(year, month + 1, 0).getDate()));

  const thisMonth = clamp(today.getFullYear(), today.getMonth());
  if (thisMonth.getDate() > today.getDate()) return thisMonth;
  return clamp(today.getFullYear(), today.getMonth() + 1);
}

/**
 * Month of the last payment of an instalment ("May 2027"), counting this
 * month's payment if its day has not come yet (same rule as the server).
 */
export function lastPaymentMonth(debitDay: number, paymentsLeft: number, today = new Date()): string {
  const daysThisMonth = new Date(today.getFullYear(), today.getMonth() + 1, 0).getDate();
  const takenThisMonth = Math.min(debitDay, daysThisMonth) < today.getDate();
  const offset = paymentsLeft - 1 + (takenThisMonth ? 1 : 0);
  const last = new Date(today.getFullYear(), today.getMonth() + offset, 1);
  return last.toLocaleDateString("en-GB", { month: "long", year: "numeric" });
}
