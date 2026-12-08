/** "1 250 DT", "-120 DT": amounts as the header and banners show them. */
export function formatDt(value: string | number): string {
  const amount = Number(value);
  if (!Number.isFinite(amount)) return `${value} DT`;
  // fr-TN groups digits with U+202F, which is almost invisible at 14px: use a normal no-break space.
  return `${amount.toLocaleString("fr-TN", { maximumFractionDigits: 3 }).replace(/\u202f/g, "\u00a0")} DT`;
}
