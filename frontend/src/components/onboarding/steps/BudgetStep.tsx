"use client";

import { useEffect, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { LABEL_CLASS } from "@/components/auth/TextField";
import { ArrowUpIcon } from "@/components/ui/icons";
import { getBudget, getFinancialSummary, saveBudget } from "@/lib/api/onboarding";
import { BUDGET_KEY, SUMMARY_KEY } from "@/lib/onboarding/keys";
import {
  DAYS_OF_MONTH,
  formatDT,
  nextPayday,
  ordinal,
  toInput,
  toNumber,
} from "@/lib/onboarding/format";
import {
  LIMIT_MODES,
  PAYMENT_METHODS,
  budgetSchema,
  type BudgetInput,
  type BudgetValues,
} from "@/lib/onboarding/schemas";
import type { StepProps } from "@/lib/onboarding/types";
import { refreshAfterBudgetChange } from "@/lib/budget/refresh";
import {
  Chip,
  MoneyField,
  SectionLabel,
  SelectField,
  EditFooter,
  StepFooter,
  StepLoadState,
  StepShell,
} from "../ui";


export function BudgetStep({ onComplete, onBack, onSkip, editing = false }: StepProps) {
  const queryClient = useQueryClient();
  const [submitError, setSubmitError] = useState("");

  const budgetQuery = useQuery({ queryKey: BUDGET_KEY, queryFn: getBudget });
  const summaryQuery = useQuery({ queryKey: SUMMARY_KEY, queryFn: getFinancialSummary });

  const {
    control,
    register,
    handleSubmit,
    setValue,
    reset,
    resetField,
    formState: { errors, isSubmitting, isDirty },
  } = useForm<BudgetInput, unknown, BudgetValues>({
    resolver: zodResolver(budgetSchema),
    defaultValues: {
      starting_balance: "",
      payday_day: "",
      savings: "0",
      monthly_limit_mode: "off",
      monthly_purchase_limit: "",
      monthly_limit_percent: "",
      max_instalment: "0",
      payment_methods: [],
    },
  });

  useEffect(() => {
    const budget = budgetQuery.data;
    if (!budget) return;
    reset({
      starting_balance: toInput(budget.starting_balance),
      payday_day: budget.payday_day ?? "",
      savings: toInput(budget.savings) || "0",
      // Legacy: "fixed" with no amount meant "no limit".
      monthly_limit_mode:
        budget.monthly_limit_mode === "fixed" && budget.monthly_purchase_limit == null ? "off" : budget.monthly_limit_mode,
      monthly_purchase_limit: toInput(budget.monthly_purchase_limit),
      monthly_limit_percent: toInput(budget.monthly_limit_percent),
      max_instalment: toInput(budget.max_instalment) || "0",
      payment_methods: budget.payment_methods,
    });
  }, [budgetQuery.data, reset]);

  const watched = useWatch({ control });
  const selectedMethods = (watched.payment_methods ?? []).filter(
    (method): method is string => typeof method === "string",
  );

  type ActiveMode = "fixed" | "percent";
  // The mode to restore when the switch is turned back on (set only by user actions).
  const [lastMode, setLastMode] = useState<ActiveMode | null>(null);
  const limitOn = watched.monthly_limit_mode !== "off";
  const limitMode: ActiveMode = watched.monthly_limit_mode === "percent" ? "percent" : "fixed";

  function chooseMode(mode: ActiveMode) {
    setLastMode(mode);
    setValue("monthly_limit_mode", mode, { shouldDirty: true, shouldValidate: true });
  }

  function toggleLimit() {
    if (limitOn) {
      setLastMode(limitMode);
      // The amount and percentage stay saved for later; drop a half-typed invalid value.
      if (errors.monthly_limit_percent) resetField("monthly_limit_percent");
      if (errors.monthly_purchase_limit) resetField("monthly_purchase_limit");
      setValue("monthly_limit_mode", "off", { shouldDirty: true, shouldValidate: true });
      return;
    }
    const hasPercent = Boolean(watched.monthly_limit_percent);
    const hasAmount = Boolean(watched.monthly_purchase_limit);
    const mode: ActiveMode = lastMode ?? (hasPercent ? "percent" : hasAmount ? "fixed" : "percent");
    if (mode === "percent" && !hasPercent) {
      // Suggested rule, only when no percentage was ever set.
      setValue("monthly_limit_percent", "30", { shouldDirty: true });
    }
    setValue("monthly_limit_mode", mode, { shouldDirty: true, shouldValidate: true });
  }

  function toggleMethod(method: string) {
    const updated = selectedMethods.includes(method)
      ? selectedMethods.filter((item) => item !== method)
      : [...selectedMethods, method];
    setValue("payment_methods", updated, { shouldValidate: true, shouldDirty: true });
  }

  // Live "Budget Wallet" preview: balance − savings − instalments due before payday.
  const balance = toNumber(watched.starting_balance);
  const savings = toNumber(watched.savings);
  const upcoming = toNumber(summaryQuery.data?.instalments_before_next_payday);
  const available = balance - savings - upcoming;
  const paydayDay = toNumber(watched.payday_day);
  // The next salary adds what is left of the income (rule 1): income minus fixed expenses
  // and instalments, computed by the server.
  const remainder = toNumber(summaryQuery.data?.next_payday_amount);
  const nextTopUp =
    paydayDay >= 1 && paydayDay <= 31
      ? nextPayday(paydayDay).toLocaleDateString("en-GB", { day: "numeric", month: "long" })
      : null;

  // Percent mode: a share of the money available to spend (rule 2), plus what was already
  // counted this month so a purchase is not counted twice. Same rounding as the server.
  const usedThisMonth = toNumber(summaryQuery.data?.monthly_purchase_used);
  const limitBase = available + usedThisMonth; // `available` = live form values
  const limitPercent = toNumber(watched.monthly_limit_percent);
  const percentLimit = Math.floor((Math.max(limitBase, 0) * limitPercent) / 100);
  const fixedLimit = watched.monthly_purchase_limit ? toNumber(watched.monthly_purchase_limit) : null;
  const limitAmount = !limitOn ? null : limitMode === "percent" ? percentLimit : fixedLimit;
  // Same rule as the verdicts (rules 2, 4, 10): a purchase must fit the money available AND what is left of the limit.
  const limitLeft = limitAmount === null ? null : Math.max(0, limitAmount - usedThisMonth);
  const spendNow = Math.max(0, limitLeft === null ? available : Math.min(available, limitLeft));
  const spendNote =
    available <= 0
      ? "Your savings and instalments use all your money"
      : limitOn && limitMode === "percent" && percentLimit <= 0
        ? "Too little money available for your % limit"
        : limitLeft !== null && limitLeft <= 0
          ? "Monthly limit reached"
          : limitLeft !== null && limitLeft < available
            ? "Capped by your monthly limit"
            : null;

  // The salary day is asked in step 2; only ask here if it was skipped.
  const askSalaryDay = !budgetQuery.data?.payday_day;

  async function onSubmit(values: BudgetValues) {
    setSubmitError("");
    try {
      await saveBudget(values);
      // Header amount and every verdict follow the new figures (rule 5).
      await refreshAfterBudgetChange(queryClient);
      onComplete();
    } catch {
      setSubmitError("Unable to save your budget. Please try again.");
    }
  }

  if (budgetQuery.isPending || budgetQuery.isError) {
    return <StepLoadState failed={budgetQuery.isError} onRetry={() => void budgetQuery.refetch()} />;
  }

  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate>
      <StepShell
        title="Set your budget"
        subtitle="Decide how much you want to spend and save. You can change this at any time."
        error={submitError}
        aside={
          <>
            <div className="rounded-lg bg-primary-hover p-6 text-on-primary">
              <div className="flex items-center justify-between">
                <p className="text-heading-3">Budget Wallet</p>
                <span className="rounded-pill bg-white/15 px-3 py-1 text-small font-semibold">Preview</span>
              </div>
              <p className="mt-4 text-small text-white/80">You can spend</p>
              <p className="font-display text-heading-1" aria-live="polite">
                {formatDT(spendNow)}
              </p>
              {spendNote ? <p className="text-small text-white/80">{spendNote}</p> : null}
              <hr className="my-5 border-white/25" />
              <dl className="flex flex-col gap-3 text-small">
                <div className="flex justify-between">
                  <dt className="text-white/80">Wallet balance</dt>
                  <dd className="font-semibold">{formatDT(balance)}</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-white/80">Savings set aside</dt>
                  <dd className="font-semibold">−{formatDT(savings)}</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-white/80">Upcoming instalments</dt>
                  <dd className="font-semibold">−{formatDT(upcoming)}</dd>
                </div>
                <div className="flex justify-between border-t border-white/25 pt-3">
                  <dt className="text-white/80">Available</dt>
                  <dd className="font-semibold">{formatDT(available)}</dd>
                </div>
                <div className="flex justify-between">
                  <dt className="text-white/80">Monthly limit left</dt>
                  <dd className="font-semibold">{limitLeft === null ? "No limit" : formatDT(limitLeft)}</dd>
                </div>
              </dl>
            </div>

            {nextTopUp && summaryQuery.data && Number(summaryQuery.data.total_incomes) > 0 ? (
              <div className="flex items-center gap-4 rounded-lg border border-line bg-surface px-5 py-4">
                <span className="flex size-8 shrink-0 items-center justify-center rounded-pill bg-signal-fits-tint text-signal-fits">
                  <ArrowUpIcon className="size-4" />
                </span>
                <div>
                  <p className="text-small font-semibold text-ink">Next salary: {nextTopUp}</p>
                  <p className="text-small text-muted">
                    {remainder > 0
                      ? `+ ${formatDT(remainder)} to spend: your income minus fixed expenses and instalments`
                      : "Nothing added: your fixed expenses and instalments use all your income"}
                  </p>
                </div>
              </div>
            ) : null}
          </>
        }
        footer={
          editing ? (
            <EditFooter submitting={isSubmitting} dirty={isDirty} onDiscard={() => reset()} />
          ) : (
            <StepFooter onBack={onBack} onSkip={onSkip} submitting={isSubmitting} />
          )
        }
      >
        <div className="grid gap-5 sm:grid-cols-2">
          <MoneyField
            id="starting_balance"
            label="Wallet starting balance"
            placeholder="600"
            {...register("starting_balance")}
            error={errors.starting_balance?.message}
          />
          <MoneyField
            id="savings"
            label="Savings set aside"
            placeholder="150"
            {...register("savings")}
            error={errors.savings?.message}
          />
          <fieldset className="flex flex-col gap-3 sm:col-span-2">
            <legend className={LABEL_CLASS}>Monthly shopping limit</legend>
            <button
              type="button"
              role="switch"
              aria-checked={limitOn}
              onClick={toggleLimit}
              className="flex min-h-10 items-center gap-3 self-start text-body font-semibold text-ink"
            >
              <span
                aria-hidden="true"
                className={`relative inline-block h-6 w-11 shrink-0 rounded-pill transition-colors ${limitOn ? "bg-primary" : "bg-line"}`}
              >
                <span
                  className={`absolute left-0.5 top-0.5 size-5 rounded-pill bg-white shadow transition-transform ${limitOn ? "translate-x-[1.375rem]" : ""}`}
                />
              </span>
              Use a monthly spending limit
            </button>
            {limitOn ? (
              <>
                <div className="flex flex-wrap gap-3" role="radiogroup" aria-label="How the monthly limit is set">
                  {LIMIT_MODES.map((mode) => (
                    <Chip
                      key={mode.value}
                      variant="solid"
                      selected={limitMode === mode.value}
                      onClick={() => chooseMode(mode.value)}
                    >
                      {mode.label}
                    </Chip>
                  ))}
                </div>
                {limitMode === "percent" ? (
                  <>
                    <MoneyField
                      id="monthly_limit_percent"
                      label="Share of your available money"
                      suffix="%"
                      placeholder="30"
                      step="1"
                      max="100"
                      {...register("monthly_limit_percent")}
                      error={errors.monthly_limit_percent?.message}
                    />
                    <p className="text-small text-muted" aria-live="polite">
                      {limitPercent > 0
                        ? `= ${formatDT(percentLimit)} this month (${limitPercent}% of the ${formatDT(limitBase)} you have available to spend${usedThisMonth > 0 ? `, counting the ${formatDT(usedThisMonth)} already spent this month` : ""}). It updates when your wallet, savings or instalments change.`
                        : "Your limit will be a share of the money you have available to spend."}
                    </p>
                  </>
                ) : (
                  <>
                    <MoneyField
                      id="monthly_purchase_limit"
                      label="Amount"
                      placeholder="250"
                      {...register("monthly_purchase_limit")}
                      error={errors.monthly_purchase_limit?.message}
                    />
                    <p className="text-small text-muted">The most you want to spend on purchases each month.</p>
                  </>
                )}
              </>
            ) : (
              <p className="text-small text-muted">
                No limit: a product fits when its price is within the money available to spend. Your amount and
                percentage are kept for when you turn it back on.
              </p>
            )}
          </fieldset>
          <MoneyField
            id="max_instalment"
            label="Largest instalment you accept"
            suffix="DT / month"
            placeholder="280"
            {...register("max_instalment")}
            error={errors.max_instalment?.message}
          />
          {askSalaryDay ? (
            <SelectField id="payday_day" label="Salary day" {...register("payday_day")} error={errors.payday_day?.message}>
              <option value="">Choose a day</option>
              {DAYS_OF_MONTH.map((day) => (
                <option key={day} value={day}>
                  {ordinal(day)} of each month
                </option>
              ))}
            </SelectField>
          ) : null}
        </div>

        <section className="flex flex-col gap-3">
          <SectionLabel>How do you prefer to pay?</SectionLabel>
          <div className="flex flex-wrap gap-3" role="group" aria-label="Payment methods">
            {PAYMENT_METHODS.map((method) => (
              <Chip
                key={method.value}
                selected={selectedMethods.includes(method.value)}
                onClick={() => toggleMethod(method.value)}
              >
                {method.label}
              </Chip>
            ))}
          </div>
        </section>
      </StepShell>
    </form>
  );
}