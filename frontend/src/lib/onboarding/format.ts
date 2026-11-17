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

/** Months still to pay on an instalment that started on `startDate` (YYYY-MM-DD). */
export function monthsLeft(monthsCount: number, startDate: string, today = new Date()): number | null {
  if (!startDate || !Number.isFinite(monthsCount) || monthsCount <= 0) return null;
  const [year, month] = startDate.split("-").map(Number);
  if (!year || !month) return null;
  const elapsed = (today.getFullYear() - year) * 12 + (today.getMonth() + 1 - month);
  return Math.max(monthsCount - Math.max(elapsed, 0), 0);
}