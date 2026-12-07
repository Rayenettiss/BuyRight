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
