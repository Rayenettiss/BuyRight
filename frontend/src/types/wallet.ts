export type WalletOperationType = "top_up" | "expense" | "instalment";

export interface WalletTransaction {
  id: number;
  kind: WalletOperationType;
  label: string;
  amount: string;
  counts_toward_limit: boolean;
  instalment_id: number | null;
  occurred_on: string;
  created_at: string;
}

export interface WalletTransactionsPage {
  items: WalletTransaction[];
  total: number;
}

export interface WalletFinancialSummary {
  total_incomes: string;
  total_fixed_expenses: string;
  total_instalments: string;
  monthly_remainder: string;
  wallet_balance: string;
  savings: string;
  instalments_before_next_payday: string;
  available: string;
  monthly_purchase_limit: string | null;
  monthly_purchase_used: string;
  monthly_purchase_remaining: string | null;
  negative_available_warning: boolean;
  payday_exceeds_remainder: boolean;
}

export interface WalletOperationResponse {
  transaction: WalletTransaction;
  summary: WalletFinancialSummary;
}

export interface TopUpInput {
  amount: number;
  label?: string;
  occurred_on?: string;
}

export interface ExpenseInput {
  label: string;
  amount: number;
  counts_toward_limit?: boolean;
  occurred_on?: string;
}

export interface WalletInstalmentInput {
  label: string;
  monthly_amount: number;
  months_count: number;
  debit_day?: number;
  start_date?: string;
  counts_toward_limit?: boolean;
}
