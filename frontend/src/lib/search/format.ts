/** "Today, 10:42", "Yesterday", "Oct 8, 2026": when a search was made. */
export function formatSearchDate(value: string, now: Date = new Date()): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";

  const startOfDay = (day: Date) => new Date(day.getFullYear(), day.getMonth(), day.getDate()).getTime();
  const days = Math.round((startOfDay(now) - startOfDay(date)) / 86_400_000);

  if (days === 0) {
    const time = date.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
    return `Today, ${time}`;
  }
  if (days === 1) return "Yesterday";
  return date.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}

/** "12 products found", "1 product found", "No products found". */
export function formatResultCount(count: number): string {
  if (count === 0) return "No products found";
  return `${count} ${count === 1 ? "product" : "products"} found`;
}

/**
 * Where "Search again" goes: /search with the saved words and the search id, so the
 * results are read again from that saved search (fresh prices and verdicts, no new
 * history row). Photo searches have no words to rerun: null.
 */
export function searchAgainHref(item: { id: number; type: string; query: string | null }): string | null {
  if (item.type !== "text" || !item.query) return null;
  return `/search?q=${encodeURIComponent(item.query)}&id=${item.id}`;
}
