export interface LiveInstalment {
  monthly_amount: number;
  debit_day: number;
  months_left: number;
}

/**
 * Sum of instalment payments due between `today` and the next payday (exclusive).
 * Matches `instalments_before_next_payday` in `backend/app/services/financial.py`.
 */
export function instalmentsBeforeNextPayday(
  instalments: LiveInstalment[],
  paydayDay: number | null | undefined,
  today = new Date(),
): number {
  const todayDay = today.getDate();
  const hasPayday = typeof paydayDay === "number" && Number.isInteger(paydayDay) && paydayDay >= 1 && paydayDay <= 31;

  let total = 0;
  for (const item of instalments) {
    if (item.months_left <= 0 || item.monthly_amount <= 0) continue;
    if (item.debit_day < 1 || item.debit_day > 31) continue;

    if (!hasPayday) {
      if (item.debit_day >= todayDay) total += item.monthly_amount;
    } else if (todayDay < paydayDay) {
      if (item.debit_day >= todayDay && item.debit_day < paydayDay) total += item.monthly_amount;
    } else if (item.debit_day >= todayDay || item.debit_day < paydayDay) {
      total += item.monthly_amount;
    }
  }
  return total;
}

/** Rule 2: available = wallet_balance - savings - instalments_before_next_payday. */
export function availableToSpend(walletBalance: number, savings: number, upcomingInstalments: number): number {
  return walletBalance - savings - upcomingInstalments;
}

/** Rule 1: monthly_remainder = total_income - fixed_expenses - monthly_instalments. */
export function monthlyRemainder(totalIncome: number, fixedExpenses: number, monthlyInstalments: number): number {
  return totalIncome - fixedExpenses - monthlyInstalments;
}
