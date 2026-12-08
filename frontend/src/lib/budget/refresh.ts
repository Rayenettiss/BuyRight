import type { QueryClient } from "@tanstack/react-query";

/**
 * After any change to incomes, expenses, instalments or the budget: refresh the
 * header's "Available to spend", the setup state, financial summary and every
 * verdict (rule 5: a budget change recalculates all verdicts). The server
 * computes verdicts per request, so refetching cached queries is enough.
 *
 * Avoids invalidating ["search", "run"] (which re-POSTs and creates a duplicate
 * search-history entry); active search views use ["search", "page"] and past
 * searches use ["search-history", "detail"].
 */
export async function refreshAfterBudgetChange(queryClient: QueryClient): Promise<void> {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: ["onboarding"] }),
    queryClient.invalidateQueries({ queryKey: ["products"] }),
    queryClient.invalidateQueries({ queryKey: ["product-detail"] }),
    queryClient.invalidateQueries({ queryKey: ["product-advice"] }),
    queryClient.invalidateQueries({ queryKey: ["search", "page"] }),
    queryClient.invalidateQueries({ queryKey: ["search-history", "detail"] }),
    queryClient.invalidateQueries({ queryKey: ["wishlist"] }),
  ]);
}
