/** "1 250 DT", "-120 DT": amounts as the header and banners show them. */
export function formatDt(value: string | number): string {
  const amount = Number(value);
  if (!Number.isFinite(amount)) return `${value} DT`;
  return `${amount.toLocaleString("fr-TN", { maximumFractionDigits: 3 })} DT`;
}
