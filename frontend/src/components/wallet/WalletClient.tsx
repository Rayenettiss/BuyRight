"use client";

import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { PageContainer, PageHeader } from "@/components/app/PageContainer";
import { InlineError } from "@/components/home/Notice";
import { Button } from "@/components/ui/Button";
import { isApiError } from "@/lib/api/errors";
import { getFinancialSummary } from "@/lib/api/onboarding";
import {
  deleteWalletTransaction,
  listWalletTransactions,
  recordExpense,
  recordInstalment,
  recordTopUp,
  walletQueryKeys,
} from "@/lib/api/wallet";
import { formatDt } from "@/lib/budget/format";
import { spendView } from "@/lib/budget/spend";
import { refreshAfterBudgetChange } from "@/lib/budget/refresh";
import { SUMMARY_KEY } from "@/lib/onboarding/keys";
import type { WalletFinancialSummary, WalletOperationType, WalletTransaction } from "@/types/wallet";

const TABS: { key: WalletOperationType; label: string; description: string }[] = [
  { key: "top_up", label: "Top-up", description: "Add money to your wallet balance." },
  { key: "expense", label: "Expense", description: "Record a purchase or cash expense." },
  { key: "instalment", label: "Instalment", description: "Start a new monthly instalment plan." },
];

const KIND_STYLES: Record<WalletOperationType, { label: string; badge: string }> = {
  top_up: { label: "Top-up", badge: "bg-signal-in-tint text-signal-in" },
  expense: { label: "Expense", badge: "bg-signal-over-tint text-signal-over" },
  instalment: { label: "Instalment", badge: "bg-signal-stretch-tint text-signal-stretch" },
};

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

function errorMessage(error: unknown): string {
  if (isApiError(error)) return error.message;
  if (error instanceof Error) return error.message;
  return "Something went wrong. Please try again.";
}

export function WalletClient() {
  const queryClient = useQueryClient();
  const [activeTab, setActiveTab] = useState<WalletOperationType>("top_up");
  const [feedback, setFeedback] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  // Top-up form state
  const [topUpAmount, setTopUpAmount] = useState("");
  const [topUpLabel, setTopUpLabel] = useState("Top-up");
  const [topUpDate, setTopUpDate] = useState(todayIso);

  // Expense form state
  const [expenseLabel, setExpenseLabel] = useState("");
  const [expenseAmount, setExpenseAmount] = useState("");
  const [expenseCountsLimit, setExpenseCountsLimit] = useState(true);
  const [expenseDate, setExpenseDate] = useState(todayIso);

  // Instalment form state
  const [instLabel, setInstLabel] = useState("");
  const [instMonthly, setInstMonthly] = useState("");
  const [instMonths, setInstMonths] = useState("6");
  const [instDebitDay, setInstDebitDay] = useState(() => String(new Date().getDate()));
  const [instCountsLimit, setInstCountsLimit] = useState(true);

  const summaryQuery = useQuery({
    queryKey: SUMMARY_KEY,
    queryFn: getFinancialSummary,
  });

  const transactionsQuery = useQuery({
    queryKey: walletQueryKeys.transactions,
    queryFn: listWalletTransactions,
  });

  async function applyUpdatedSummary(summary: WalletFinancialSummary) {
    queryClient.setQueryData(SUMMARY_KEY, summary);
    await Promise.all([
      refreshAfterBudgetChange(queryClient),
      queryClient.invalidateQueries({ queryKey: walletQueryKeys.transactions }),
    ]);
  }

  const topUpMutation = useMutation({
    mutationFn: recordTopUp,
    onSuccess: async (data) => {
      await applyUpdatedSummary(data.summary);
      setTopUpAmount("");
      setTopUpLabel("Top-up");
      setFeedback({ kind: "ok", text: `Added ${formatDt(data.transaction.amount)} to your wallet.` });
    },
    onError: (err) => setFeedback({ kind: "error", text: errorMessage(err) }),
  });

  const expenseMutation = useMutation({
    mutationFn: recordExpense,
    onSuccess: async (data) => {
      await applyUpdatedSummary(data.summary);
      setExpenseLabel("");
      setExpenseAmount("");
      setFeedback({ kind: "ok", text: `Recorded expense of ${formatDt(data.transaction.amount)}.` });
    },
    onError: (err) => setFeedback({ kind: "error", text: errorMessage(err) }),
  });

  const instalmentMutation = useMutation({
    mutationFn: recordInstalment,
    onSuccess: async (data) => {
      await applyUpdatedSummary(data.summary);
      setInstLabel("");
      setInstMonthly("");
      setFeedback({
        kind: "ok",
        text: `Added instalment of ${formatDt(data.transaction.amount)}/mo.`,
      });
    },
    onError: (err) => setFeedback({ kind: "error", text: errorMessage(err) }),
  });

  const deleteMutation = useMutation({
    mutationFn: deleteWalletTransaction,
    onSuccess: async (summary) => {
      await applyUpdatedSummary(summary);
      setFeedback({ kind: "ok", text: "Operation reversed and removed." });
    },
    onError: (err) => setFeedback({ kind: "error", text: errorMessage(err) }),
  });

  function handleTopUpSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFeedback(null);
    const amount = Number(topUpAmount);
    if (!Number.isFinite(amount) || amount <= 0) {
      setFeedback({ kind: "error", text: "Enter a positive top-up amount." });
      return;
    }
    topUpMutation.mutate({
      amount,
      label: topUpLabel.trim() || "Top-up",
      occurred_on: topUpDate || todayIso(),
    });
  }

  function handleExpenseSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFeedback(null);
    const amount = Number(expenseAmount);
    if (!expenseLabel.trim()) {
      setFeedback({ kind: "error", text: "Enter a label for the expense." });
      return;
    }
    if (!Number.isFinite(amount) || amount <= 0) {
      setFeedback({ kind: "error", text: "Enter a positive expense amount." });
      return;
    }
    expenseMutation.mutate({
      label: expenseLabel.trim(),
      amount,
      counts_toward_limit: expenseCountsLimit,
      occurred_on: expenseDate || todayIso(),
    });
  }

  function handleInstalmentSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFeedback(null);
    const monthly = Number(instMonthly);
    const months = Number(instMonths);
    const debitDay = Number(instDebitDay);
    if (!instLabel.trim()) {
      setFeedback({ kind: "error", text: "Enter a label for the instalment." });
      return;
    }
    if (!Number.isFinite(monthly) || monthly <= 0) {
      setFeedback({ kind: "error", text: "Enter a positive monthly amount." });
      return;
    }
    if (!Number.isInteger(months) || months < 1) {
      setFeedback({ kind: "error", text: "Months count must be at least 1." });
      return;
    }
    if (!Number.isInteger(debitDay) || debitDay < 1 || debitDay > 31) {
      setFeedback({ kind: "error", text: "Debit day must be between 1 and 31." });
      return;
    }
    instalmentMutation.mutate({
      label: instLabel.trim(),
      monthly_amount: monthly,
      months_count: months,
      debit_day: debitDay,
      start_date: todayIso(),
      counts_toward_limit: instCountsLimit,
    });
  }

  const summary = summaryQuery.data;
  const transactions = transactionsQuery.data?.items ?? [];
  const limitNum = summary?.monthly_purchase_limit ? Number(summary.monthly_purchase_limit) : null;
  const usedNum = summary ? Number(summary.monthly_purchase_used) : 0;
  const limitPct = limitNum && limitNum > 0 ? Math.min(100, Math.round((usedNum / limitNum) * 100)) : 0;
  const limitExceeded = limitNum !== null && usedNum > limitNum;
  const spend = summary ? spendView(summary) : null;
  const limitIsWhatBinds =
    summary?.spendable_reason === "monthly_limit" || summary?.spendable_reason === "limit_reached";

  return (
    <PageContainer>
      <PageHeader
        title="Wallet"
        description="Manage top-ups, expenses, and instalments. Every operation updates your available amount and monthly limit at once."
      />

      {summaryQuery.isError ? (
        <InlineError message="We couldn\u2019t load your wallet summary." onRetry={() => void summaryQuery.refetch()} />
      ) : null}

      {/* Summary cards */}
      <section aria-label="Wallet summary" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-lg border border-line bg-surface p-5 shadow-card">
          <p className="text-small font-semibold text-muted">Available to spend</p>
          <p
            className={`mt-2 font-display text-heading-2 tabular-nums ${
              summary?.negative_available_warning ? "text-signal-over" : "text-ink"
            }`}
          >
            {summary ? formatDt(summary.available) : "—"}
          </p>
          {summary ? (
            <p className="mt-2 text-small text-muted">
              {formatDt(summary.wallet_balance)} − {formatDt(summary.savings)} savings −{" "}
              {formatDt(summary.instalments_before_next_payday)} due
            </p>
          ) : null}
          {spend && limitIsWhatBinds ? (
            <p className="mt-1 text-small text-muted">
              {spend.label}: {spend.amount}
            </p>
          ) : null}
        </div>

        <div className="rounded-lg border border-line bg-surface p-5 shadow-card">
          <p className="text-small font-semibold text-muted">Wallet balance</p>
          <p className="mt-2 font-display text-heading-2 tabular-nums text-ink">
            {summary ? formatDt(summary.wallet_balance) : "—"}
          </p>
          {summary ? (
            <p className="mt-2 text-small text-muted">Savings reserved: {formatDt(summary.savings)}</p>
          ) : null}
        </div>

        <div className="rounded-lg border border-line bg-surface p-5 shadow-card">
          <p className="text-small font-semibold text-muted">Monthly limit used</p>
          <p
            className={`mt-2 font-display text-heading-2 tabular-nums ${
              limitExceeded ? "text-signal-over" : "text-ink"
            }`}
          >
            {summary ? formatDt(summary.monthly_purchase_used) : "—"}
          </p>
          {summary && limitNum !== null ? (
            <div className="mt-2 flex flex-col gap-1.5">
              <div className="h-2 w-full overflow-hidden rounded-pill bg-page">
                <div
                  className={`h-full rounded-pill transition-all ${
                    limitExceeded ? "bg-signal-over" : "bg-primary"
                  }`}
                  style={{ width: `${limitPct}%` }}
                />
              </div>
              <p className="text-small text-muted">
                {formatDt(summary.monthly_purchase_remaining ?? "0")} left of{" "}
                {formatDt(summary.monthly_purchase_limit ?? "0")}
              </p>
              {summary.monthly_limit_mode === "percent" && summary.monthly_limit_percent ? (
                <p className="text-small text-muted">
                  {Number(summary.monthly_limit_percent)}% of{" "}
                  {formatDt(Number(summary.available) + usedNum)} available this month
                </p>
              ) : null}
            </div>
          ) : (
            <p className="mt-2 text-small text-muted">No monthly limit</p>
          )}
        </div>

        <div className="rounded-lg border border-line bg-surface p-5 shadow-card">
          <p className="text-small font-semibold text-muted">Instalments before payday</p>
          <p className="mt-2 font-display text-heading-2 tabular-nums text-ink">
            {summary ? formatDt(summary.instalments_before_next_payday) : "—"}
          </p>
          {summary ? (
            <p className="mt-2 text-small text-muted">
              Total monthly commitments: {formatDt(summary.total_instalments)}
            </p>
          ) : null}
        </div>
      </section>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Operation form */}
        <section id="new-operation" className="scroll-mt-24 rounded-lg border border-line bg-surface p-5 shadow-card md:p-6 lg:col-span-5">
          <h2 className="font-display text-heading-3 text-ink">New operation</h2>
          <div className="mt-4 grid grid-cols-3 gap-2 rounded-md bg-page p-1" role="tablist">
            {TABS.map((tab) => {
              const active = activeTab === tab.key;
              return (
                <button
                  key={tab.key}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => {
                    setActiveTab(tab.key);
                    setFeedback(null);
                  }}
                  className={`min-h-10 rounded-sm px-3 py-2 text-small font-semibold transition-colors ${
                    active ? "bg-surface text-ink shadow-card" : "text-ink-secondary hover:text-ink"
                  }`}
                >
                  {tab.label}
                </button>
              );
            })}
          </div>

          <p className="mt-3 text-small text-muted">
            {TABS.find((t) => t.key === activeTab)?.description}
          </p>

          {feedback ? (
            <div
              role="status"
              className={`mt-4 rounded-md px-3.5 py-2.5 text-small font-medium ${
                feedback.kind === "ok"
                  ? "bg-signal-in-tint text-signal-in"
                  : "bg-signal-over-tint text-signal-over"
              }`}
            >
              {feedback.text}
            </div>
          ) : null}

          {activeTab === "top_up" ? (
            <form onSubmit={handleTopUpSubmit} className="mt-4 flex flex-col gap-4">
              <div>
                <label htmlFor="topup-amount" className="block text-small font-semibold text-ink">
                  Amount (DT)
                </label>
                <input
                  id="topup-amount"
                  type="number"
                  step="0.001"
                  min="0.001"
                  required
                  value={topUpAmount}
                  onChange={(e) => setTopUpAmount(e.target.value)}
                  placeholder="e.g. 200"
                  className="mt-1.5 h-11 w-full rounded-md border border-line bg-page px-3.5 text-body text-ink focus:border-focus focus:bg-surface focus:outline-none"
                />
              </div>
              <div>
                <label htmlFor="topup-label" className="block text-small font-semibold text-ink">
                  Label
                </label>
                <input
                  id="topup-label"
                  type="text"
                  maxLength={120}
                  value={topUpLabel}
                  onChange={(e) => setTopUpLabel(e.target.value)}
                  placeholder="e.g. Payday bonus"
                  className="mt-1.5 h-11 w-full rounded-md border border-line bg-page px-3.5 text-body text-ink focus:border-focus focus:bg-surface focus:outline-none"
                />
              </div>
              <div>
                <label htmlFor="topup-date" className="block text-small font-semibold text-ink">
                  Date
                </label>
                <input
                  id="topup-date"
                  type="date"
                  value={topUpDate}
                  onChange={(e) => setTopUpDate(e.target.value)}
                  className="mt-1.5 h-11 w-full rounded-md border border-line bg-page px-3.5 text-body text-ink focus:border-focus focus:bg-surface focus:outline-none"
                />
              </div>
              <Button type="submit" loading={topUpMutation.isPending} loadingLabel="Adding...">
                Add top-up
              </Button>
            </form>
          ) : null}

          {activeTab === "expense" ? (
            <form onSubmit={handleExpenseSubmit} className="mt-4 flex flex-col gap-4">
              <div>
                <label htmlFor="expense-label" className="block text-small font-semibold text-ink">
                  Label
                </label>
                <input
                  id="expense-label"
                  type="text"
                  required
                  maxLength={120}
                  value={expenseLabel}
                  onChange={(e) => setExpenseLabel(e.target.value)}
                  placeholder="e.g. Headphones"
                  className="mt-1.5 h-11 w-full rounded-md border border-line bg-page px-3.5 text-body text-ink focus:border-focus focus:bg-surface focus:outline-none"
                />
              </div>
              <div>
                <label htmlFor="expense-amount" className="block text-small font-semibold text-ink">
                  Amount (DT)
                </label>
                <input
                  id="expense-amount"
                  type="number"
                  step="0.001"
                  min="0.001"
                  required
                  value={expenseAmount}
                  onChange={(e) => setExpenseAmount(e.target.value)}
                  placeholder="e.g. 120"
                  className="mt-1.5 h-11 w-full rounded-md border border-line bg-page px-3.5 text-body text-ink focus:border-focus focus:bg-surface focus:outline-none"
                />
              </div>
              <div>
                <label htmlFor="expense-date" className="block text-small font-semibold text-ink">
                  Date
                </label>
                <input
                  id="expense-date"
                  type="date"
                  value={expenseDate}
                  onChange={(e) => setExpenseDate(e.target.value)}
                  className="mt-1.5 h-11 w-full rounded-md border border-line bg-page px-3.5 text-body text-ink focus:border-focus focus:bg-surface focus:outline-none"
                />
              </div>
              <label className="flex items-center gap-2.5 text-small text-ink">
                <input
                  type="checkbox"
                  checked={expenseCountsLimit}
                  onChange={(e) => setExpenseCountsLimit(e.target.checked)}
                  className="size-4 rounded border-line accent-primary"
                />
                Count toward monthly purchase limit
              </label>
              <Button type="submit" loading={expenseMutation.isPending} loadingLabel="Saving...">
                Record expense
              </Button>
            </form>
          ) : null}

          {activeTab === "instalment" ? (
            <form onSubmit={handleInstalmentSubmit} className="mt-4 flex flex-col gap-4">
              <div>
                <label htmlFor="inst-label" className="block text-small font-semibold text-ink">
                  Label
                </label>
                <input
                  id="inst-label"
                  type="text"
                  required
                  maxLength={120}
                  value={instLabel}
                  onChange={(e) => setInstLabel(e.target.value)}
                  placeholder="e.g. Laptop 6x"
                  className="mt-1.5 h-11 w-full rounded-md border border-line bg-page px-3.5 text-body text-ink focus:border-focus focus:bg-surface focus:outline-none"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="inst-monthly" className="block text-small font-semibold text-ink">
                    Monthly (DT)
                  </label>
                  <input
                    id="inst-monthly"
                    type="number"
                    step="0.001"
                    min="0.001"
                    required
                    value={instMonthly}
                    onChange={(e) => setInstMonthly(e.target.value)}
                    placeholder="e.g. 250"
                    className="mt-1.5 h-11 w-full rounded-md border border-line bg-page px-3.5 text-body text-ink focus:border-focus focus:bg-surface focus:outline-none"
                  />
                </div>
                <div>
                  <label htmlFor="inst-months" className="block text-small font-semibold text-ink">
                    Months
                  </label>
                  <input
                    id="inst-months"
                    type="number"
                    min="1"
                    max="120"
                    required
                    value={instMonths}
                    onChange={(e) => setInstMonths(e.target.value)}
                    className="mt-1.5 h-11 w-full rounded-md border border-line bg-page px-3.5 text-body text-ink focus:border-focus focus:bg-surface focus:outline-none"
                  />
                </div>
              </div>
              <div>
                <label htmlFor="inst-day" className="block text-small font-semibold text-ink">
                  Debit day of month (1–31)
                </label>
                <input
                  id="inst-day"
                  type="number"
                  min="1"
                  max="31"
                  required
                  value={instDebitDay}
                  onChange={(e) => setInstDebitDay(e.target.value)}
                  className="mt-1.5 h-11 w-full rounded-md border border-line bg-page px-3.5 text-body text-ink focus:border-focus focus:bg-surface focus:outline-none"
                />
              </div>
              <label className="flex items-center gap-2.5 text-small text-ink">
                <input
                  type="checkbox"
                  checked={instCountsLimit}
                  onChange={(e) => setInstCountsLimit(e.target.checked)}
                  className="size-4 rounded border-line accent-primary"
                />
                Count this month toward monthly purchase limit
              </label>
              <Button type="submit" loading={instalmentMutation.isPending} loadingLabel="Adding...">
                Add instalment
              </Button>
            </form>
          ) : null}
        </section>

        {/* History list */}
        <section className="rounded-lg border border-line bg-surface p-5 shadow-card md:p-6 lg:col-span-7">
          <div className="flex items-center justify-between">
            <h2 className="font-display text-heading-3 text-ink">Recent operations</h2>
            <span className="text-small text-muted">{transactions.length} total</span>
          </div>

          {transactionsQuery.isPending ? (
            <div className="mt-4 flex flex-col gap-3">
              {[1, 2, 3].map((n) => (
                <div key={n} className="h-14 animate-pulse rounded-md bg-page" />
              ))}
            </div>
          ) : transactionsQuery.isError ? (
            <div className="mt-4">
              <InlineError
                message="We couldn\u2019t load your operations."
                onRetry={() => void transactionsQuery.refetch()}
              />
            </div>
          ) : transactions.length === 0 ? (
            <div className="mt-6 rounded-md border border-dashed border-line bg-page p-6 text-center">
              <p className="text-body font-medium text-ink">No wallet operations yet</p>
              <p className="mt-1 text-small text-muted">
                Record a top-up, expense, or instalment to see it here.
              </p>
              <a
                href="#new-operation"
                className="mt-3 inline-flex min-h-10 items-center text-small font-semibold text-primary hover:underline"
              >
                Add an operation
              </a>
            </div>
          ) : (
            <ul className="mt-4 divide-y divide-line">
              {transactions.map((tx) => (
                <TransactionRow
                  key={tx.id}
                  tx={tx}
                  deleting={deleteMutation.isPending && deleteMutation.variables === tx.id}
                  onDelete={() => {
                    setFeedback(null);
                    deleteMutation.mutate(tx.id);
                  }}
                />
              ))}
            </ul>
          )}
        </section>
      </div>
    </PageContainer>
  );
}

function TransactionRow({
  tx,
  deleting,
  onDelete,
}: {
  tx: WalletTransaction;
  deleting: boolean;
  onDelete: () => void;
}) {
  const style = KIND_STYLES[tx.kind];
  const prefix = tx.kind === "top_up" ? "+" : tx.kind === "expense" ? "−" : "";
  const suffix = tx.kind === "instalment" ? "/mo" : "";

  return (
    <li className="flex flex-wrap items-center justify-between gap-3 py-3.5">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className={`rounded-pill px-2.5 py-0.5 text-small font-semibold ${style.badge}`}>
            {style.label}
          </span>
          <span className="truncate text-body font-medium text-ink">{tx.label}</span>
          {tx.counts_toward_limit ? (
            <span className="rounded-pill border border-line bg-page px-2 py-0.5 text-small text-muted">
              Counts toward limit
            </span>
          ) : null}
        </div>
        <p className="mt-1 text-small text-muted">{tx.occurred_on}</p>
      </div>

      <div className="flex items-center gap-3">
        <span
          className={`font-display text-body font-semibold tabular-nums ${
            tx.kind === "top_up" ? "text-signal-in" : "text-ink"
          }`}
        >
          {prefix}
          {formatDt(tx.amount)}
          {suffix}
        </span>
        <button
          type="button"
          disabled={deleting}
          onClick={onDelete}
          aria-label={`Undo ${tx.label}`}
          className="min-h-10 rounded-sm border border-line px-3 py-1 text-small font-medium text-ink-secondary transition-colors hover:bg-page hover:text-signal-over disabled:opacity-50"
        >
          {deleting ? "..." : "Undo"}
        </button>
      </div>
    </li>
  );
}
