import type { QueryClient } from "@tanstack/react-query";

/**
 * After any change to incomes, expenses, instalments or the budget: refresh the
 * header's "Available to spend", the setup state and every verdict (rule 5:
 * a budget change recalculates all verdicts). The server computes verdicts per
 * request, so refetching the product queries is enough.
 *
 * Use it after every save that touches money, including the wallet's budget
 * edit (M5-05).
 */
export async function refreshAfterBudgetChange(queryClient: QueryClient): Promise<void> {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: ["onboarding"] }),
    queryClient.invalidateQueries({ queryKey: ["products"] }),
    queryClient.invalidateQueries({ queryKey: ["product-detail"] }),
  ]);
}
