"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useFieldArray, useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { FormAlert } from "@/components/auth/FormAlert";
import { PageContainer, PageHeader } from "@/components/app/PageContainer";
import {
  Chip,
  MoneyField,
  Panel,
  ROW_INPUT_CLASS,
  ROW_NAME_CLASS,
  RemoveRowButton,
  RowList,
  SectionLabel,
  SelectField,
  StepLoadState,
  firstRowError,
} from "@/components/onboarding/ui";
import { Button } from "@/components/ui/Button";
import { ArrowRightIcon, ArrowUpIcon, CheckCircleIcon } from "@/components/ui/icons";
import { getBudget, getFinances, saveBudget, saveFinances } from "@/lib/api/onboarding";
import {
  availableToSpend,
  instalmentsBeforeNextPayday,
  monthlyRemainder,
} from "@/lib/budget/calculations";
import { formatDt } from "@/lib/budget/format";
import { refreshAfterBudgetChange } from "@/lib/budget/refresh";
import { walletSchema, type WalletInput, type WalletValues } from "@/lib/budget/schema";
import { BUDGET_KEY, FINANCES_KEY } from "@/lib/onboarding/keys";
import {
  DAYS_OF_MONTH,
  lastPaymentMonth,
  nextPayday,
  ordinal,
  toInput,
  toNumber,
} from "@/lib/onboarding/format";
import { PAYMENT_METHODS } from "@/lib/onboarding/schemas";
import type { components } from "@/types/api";

type SetupFinancesOut = components["schemas"]["SetupFinancesOut"];
type SetupBudgetOut = components["schemas"]["SetupBudgetOut"];

const SALARY_LABEL = "Salary";
const OTHER_INCOME_LABEL = "Other income";

const EMPTY_EXPENSE = { label: "", amount: "" };
const EMPTY_INSTALMENT = { label: "", monthly_amount: "", debit_day: "", months_left: "" };

const BOXED_INPUT_CLASS =
  "h-10 w-full min-w-0 rounded-sm border border-line bg-surface px-3 text-small text-ink placeholder:text-muted hover:border-primary focus-visible:border-focus focus-visible:outline-none aria-invalid:border-signal-over";

const DISCARD_BTN_CLASS =
  "inline-flex h-11 items-center justify-center rounded-md border border-line bg-surface px-5 text-small font-semibold text-ink transition-colors hover:bg-selected focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus disabled:cursor-not-allowed disabled:opacity-50";

function toWalletDefaults(finances: SetupFinancesOut, budget: SetupBudgetOut | null): WalletInput {
  const salary =
    finances.incomes.find((income) => income.label === SALARY_LABEL) ?? finances.incomes[0];
  const other = finances.incomes
    .filter((income) => income !== salary)
    .reduce((sum, income) => sum + toNumber(income.amount), 0);

  return {
    starting_balance: budget ? toInput(budget.starting_balance) || "0" : "0",
    payday_amount: budget ? toInput(budget.payday_amount) : "",
    payday_day: budget?.payday_day ?? finances.salary_day ?? "",
    savings: budget ? toInput(budget.savings) || "0" : "0",
    monthly_purchase_limit: budget ? toInput(budget.monthly_purchase_limit) : "",
    max_instalment: budget ? toInput(budget.max_instalment) || "0" : "",
    payment_methods: budget?.payment_methods ?? [],
    monthly_income: toInput(salary?.amount),
    other_income: other > 0 ? String(other) : "",
    expenses: finances.expenses.map((item) => ({
      label: item.label,
      amount: toInput(item.amount),
    })),
    instalments: finances.instalments.map((item) => ({
      label: item.label,
      monthly_amount: toInput(item.monthly_amount),
      debit_day: item.debit_day,
      months_left: item.months_left,
    })),
  };
}

export function WalletClient() {
  const queryClient = useQueryClient();
  const [submitError, setSubmitError] = useState("");
  const [savedNotice, setSavedNotice] = useState(false);

  const financesQuery = useQuery({ queryKey: FINANCES_KEY, queryFn: getFinances });
  const budgetQuery = useQuery({ queryKey: BUDGET_KEY, queryFn: getBudget });

  const {
    control,
    register,
    handleSubmit,
    setValue,
    reset,
    formState: { errors, isDirty, isSubmitting, dirtyFields },
  } = useForm<WalletInput, unknown, WalletValues>({
    resolver: zodResolver(walletSchema),
    defaultValues: {
      starting_balance: "0",
      payday_amount: "",
      payday_day: "",
      savings: "0",
      monthly_purchase_limit: "",
      max_instalment: "",
      payment_methods: [],
      monthly_income: "",
      other_income: "",
      expenses: [],
      instalments: [],
    },
  });

  const expenses = useFieldArray({ control, name: "expenses" });
  const instalments = useFieldArray({ control, name: "instalments" });

  const savedValues = useMemo(() => {
    if (!financesQuery.data || budgetQuery.data === undefined) return null;
    return toWalletDefaults(financesQuery.data, budgetQuery.data);
  }, [financesQuery.data, budgetQuery.data]);

  // Populate form from server when data first loads or updates cleanly while not editing.
  useEffect(() => {
    if (!savedValues || isDirty) return;
    reset(savedValues);
  }, [savedValues, isDirty, reset]);

  // Warn before closing/reloading the tab when there are unsaved changes.
  useEffect(() => {
    if (!isDirty) return;
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [isDirty]);

  const watched = useWatch({ control });
  const selectedMethods = (watched.payment_methods ?? []).filter(
    (method): method is string => typeof method === "string",
  );

  function toggleMethod(method: string) {
    const updated = selectedMethods.includes(method)
      ? selectedMethods.filter((item) => item !== method)
      : [...selectedMethods, method];
    setValue("payment_methods", updated, { shouldDirty: true, shouldValidate: true });
  }

  const handleDiscard = useCallback(() => {
    if (!savedValues) return;
    setSubmitError("");
    setSavedNotice(false);
    reset(savedValues);
  }, [reset, savedValues]);

  // Live calculations: mirror backend rules 1, 2, 6, 7.
  const balance = toNumber(watched.starting_balance);
  const savings = toNumber(watched.savings);
  const paydayAmount = toNumber(watched.payday_amount);
  const paydayDayNum = toNumber(watched.payday_day);
  const paydayDay = paydayDayNum >= 1 && paydayDayNum <= 31 ? paydayDayNum : null;

  const liveInstalments = (watched.instalments ?? []).map((item) => ({
    monthly_amount: toNumber(item?.monthly_amount),
    debit_day: toNumber(item?.debit_day),
    months_left: toNumber(item?.months_left),
  }));
  const upcomingInstalments = instalmentsBeforeNextPayday(liveInstalments, paydayDay);
  const liveAvailable = availableToSpend(balance, savings, upcomingInstalments);

  const income = toNumber(watched.monthly_income) + toNumber(watched.other_income);
  const fixedExpenses = (watched.expenses ?? []).reduce(
    (sum, item) => sum + toNumber(item?.amount),
    0,
  );
  const instalmentTotal = liveInstalments.reduce(
    (sum, item) => sum + (item.months_left > 0 ? item.monthly_amount : 0),
    0,
  );
  const leftEachMonth = monthlyRemainder(income, fixedExpenses, instalmentTotal);
  const paydayExceeds = paydayAmount > leftEachMonth;
  const limitRaw = watched.monthly_purchase_limit;
  const hasLimit = typeof limitRaw === "string" ? limitRaw.trim() !== "" : limitRaw !== null && limitRaw !== undefined;
  const limitAmount = hasLimit ? toNumber(limitRaw) : null;

  const share = (value: number) =>
    income > 0 ? `${Math.min(100, Math.max(0, (value / income) * 100))}%` : "0%";

  const nextTopUp =
    paydayDay !== null
      ? nextPayday(paydayDay).toLocaleDateString("en-GB", { day: "numeric", month: "long" })
      : null;

  const savedAvailable = useMemo(() => {
    if (!savedValues) return null;
    const savedBal = toNumber(savedValues.starting_balance);
    const savedSav = toNumber(savedValues.savings);
    const savedPayday = toNumber(savedValues.payday_day);
    const savedInsts = (savedValues.instalments ?? []).map((item) => ({
      monthly_amount: toNumber(item.monthly_amount),
      debit_day: toNumber(item.debit_day),
      months_left: toNumber(item.months_left),
    }));
    const savedUpcoming = instalmentsBeforeNextPayday(
      savedInsts,
      savedPayday >= 1 && savedPayday <= 31 ? savedPayday : null,
    );
    return availableToSpend(savedBal, savedSav, savedUpcoming);
  }, [savedValues]);

  async function onSubmit(values: WalletValues) {
    setSubmitError("");
    setSavedNotice(false);

    const financesChanged = Boolean(
      dirtyFields.monthly_income ||
        dirtyFields.other_income ||
        dirtyFields.expenses ||
        dirtyFields.instalments ||
        dirtyFields.payday_day,
    );
    const budgetChanged = Boolean(
      dirtyFields.starting_balance ||
        dirtyFields.payday_amount ||
        dirtyFields.payday_day ||
        dirtyFields.savings ||
        dirtyFields.monthly_purchase_limit ||
        dirtyFields.max_instalment ||
        dirtyFields.payment_methods ||
        budgetQuery.data === null,
    );

    let savedFinances = false;
    try {
      if (financesChanged) {
        await saveFinances({
          incomes: [
            { label: SALARY_LABEL, amount: values.monthly_income },
            ...(values.other_income ? [{ label: OTHER_INCOME_LABEL, amount: values.other_income }] : []),
          ],
          expenses: values.expenses,
          instalments: values.instalments,
          salary_day: values.payday_day,
        });
        savedFinances = true;
      }

      if (budgetChanged) {
        await saveBudget({
          starting_balance: values.starting_balance,
          payday_amount: values.payday_amount,
          payday_day: values.payday_day,
          savings: values.savings,
          monthly_purchase_limit: values.monthly_purchase_limit,
          max_instalment: values.max_instalment,
          payment_methods: values.payment_methods,
        });
      }

      const nextSaved: WalletInput = {
        starting_balance: String(values.starting_balance),
        payday_amount: String(values.payday_amount),
        payday_day: values.payday_day,
        savings: String(values.savings),
        monthly_purchase_limit:
          values.monthly_purchase_limit === null ? "" : String(values.monthly_purchase_limit),
        max_instalment: String(values.max_instalment),
        payment_methods: values.payment_methods,
        monthly_income: String(values.monthly_income),
        other_income: values.other_income === null ? "" : String(values.other_income),
        expenses: values.expenses.map((item) => ({
          label: item.label,
          amount: String(item.amount),
        })),
        instalments: values.instalments.map((item) => ({
          label: item.label,
          monthly_amount: String(item.monthly_amount),
          debit_day: item.debit_day,
          months_left: item.months_left,
        })),
      };

      reset(nextSaved);
      await refreshAfterBudgetChange(queryClient);
      setSavedNotice(true);
    } catch {
      if (savedFinances) {
        void refreshAfterBudgetChange(queryClient);
      }
      setSubmitError("Unable to save your budget changes. Please check your entries and try again.");
    }
  }

  const isLoading = financesQuery.isPending || budgetQuery.isPending;
  const hasError = financesQuery.isError || budgetQuery.isError;

  if (isLoading || hasError) {
    return (
      <PageContainer>
        <PageHeader
          title="Wallet"
          description="Edit your balance, income, monthly limits, and instalments."
        />
        <StepLoadState
          failed={hasError}
          onRetry={() => {
            if (financesQuery.isError) void financesQuery.refetch();
            if (budgetQuery.isError) void budgetQuery.refetch();
          }}
        />
      </PageContainer>
    );
  }

  const actionControls = (
    <div className="flex shrink-0 items-center gap-3">
      <button
        type="button"
        onClick={handleDiscard}
        disabled={!isDirty || isSubmitting}
        className={DISCARD_BTN_CLASS}
      >
        Discard
      </button>
      <Button
        type="submit"
        variant="primary"
        loading={isSubmitting}
        loadingLabel="Saving..."
        disabled={!isDirty || isSubmitting}
        className="h-11 !w-auto shrink-0 px-6 text-small"
      >
        Save changes
      </Button>
    </div>
  );

  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate>
      <PageContainer>
        <PageHeader
          title="Wallet"
          description="Adjust your balance, income, or limits. Saving recomputes your available amount and every product verdict."
        />

        {submitError ? <FormAlert message={submitError} /> : null}

        {savedNotice && !isDirty ? (
          <div
            role="status"
            className="flex flex-col gap-2 rounded-md border border-signal-fits bg-signal-fits-tint px-4 py-3 text-small text-ink sm:flex-row sm:items-center sm:justify-between"
          >
            <p className="flex items-center gap-2 font-medium">
              <CheckCircleIcon className="size-5 shrink-0 text-signal-fits" />
              Budget saved. Your available amount and all product verdicts have been recalculated.
            </p>
            <Link
              href="/results"
              className="inline-flex shrink-0 items-center gap-1.5 font-semibold text-signal-fits hover:underline"
            >
              View updated verdicts
              <ArrowRightIcon className="size-4" />
            </Link>
          </div>
        ) : null}

        {isDirty ? (
          <div
            role="status"
            className="flex flex-col gap-2 rounded-md border border-primary/30 bg-selected px-4 py-3 text-small text-ink sm:flex-row sm:items-center sm:justify-between"
          >
            <p>
              <strong className="font-semibold">Unsaved changes.</strong> The wallet preview reflects your edits—save to update your verdicts or discard to revert.
            </p>
          </div>
        ) : null}

        <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,22rem)] lg:items-start lg:gap-10">
          {/* Left column: editable sections */}
          <div className="flex min-w-0 flex-col gap-6">
            <section aria-labelledby="wallet-limits-heading" className="rounded-lg border border-line bg-surface p-5 shadow-card md:p-6">
              <div className="mb-5">
                <h2 id="wallet-limits-heading" className="font-display text-heading-3 text-ink">
                  Wallet &amp; limits
                </h2>
                <p className="mt-1 text-small text-muted">
                  Controls how much is available today and the spending caps used for product verdicts.
                </p>
              </div>

              <div className="grid gap-5 sm:grid-cols-2">
                <MoneyField
                  id="starting_balance"
                  label="Wallet balance"
                  placeholder="600"
                  {...register("starting_balance")}
                  error={errors.starting_balance?.message}
                />
                <MoneyField
                  id="payday_amount"
                  label="Added on salary"
                  placeholder="800"
                  {...register("payday_amount")}
                  error={errors.payday_amount?.message}
                />
                <SelectField
                  id="payday_day"
                  label="Salary day"
                  {...register("payday_day")}
                  error={errors.payday_day?.message}
                >
                  <option value="">Choose a day</option>
                  {DAYS_OF_MONTH.map((day) => (
                    <option key={day} value={day}>
                      {ordinal(day)} of each month
                    </option>
                  ))}
                </SelectField>
                <MoneyField
                  id="savings"
                  label="Monthly savings"
                  placeholder="150"
                  {...register("savings")}
                  error={errors.savings?.message}
                />
                <div className="flex flex-col gap-1">
                  <MoneyField
                    id="monthly_purchase_limit"
                    label="Monthly shopping limit"
                    placeholder="No limit"
                    {...register("monthly_purchase_limit")}
                    error={errors.monthly_purchase_limit?.message}
                  />
                  <p className="text-small text-muted">Leave blank for no monthly cap.</p>
                </div>
                <MoneyField
                  id="max_instalment"
                  label="Largest instalment you accept"
                  suffix="DT / month"
                  placeholder="280"
                  {...register("max_instalment")}
                  error={errors.max_instalment?.message}
                />
              </div>

              <div className="mt-6 flex flex-col gap-3">
                <SectionLabel>Preferred payment methods</SectionLabel>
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
              </div>
            </section>

            <section aria-labelledby="income-obligations-heading" className="rounded-lg border border-line bg-surface p-5 shadow-card md:p-6">
              <div className="mb-5">
                <h2 id="income-obligations-heading" className="font-display text-heading-3 text-ink">
                  Income, expenses &amp; instalments
                </h2>
                <p className="mt-1 text-small text-muted">
                  Updates what you have left each month and the instalments due before your next payday.
                </p>
              </div>

              <div className="grid gap-5 sm:grid-cols-2">
                <MoneyField
                  id="monthly_income"
                  label="Monthly income"
                  placeholder="1500"
                  {...register("monthly_income")}
                  error={errors.monthly_income?.message}
                />
                <MoneyField
                  id="other_income"
                  label="Other income (optional)"
                  placeholder="0"
                  {...register("other_income")}
                  error={errors.other_income?.message}
                />
              </div>

              <div className="mt-6 flex flex-col gap-2">
                <SectionLabel hint="leave empty if none">Fixed monthly expenses</SectionLabel>
                <RowList addLabel="Add expense" onAdd={() => expenses.append(EMPTY_EXPENSE)}>
                  {expenses.fields.map((field, index) => {
                    const rowError = firstRowError(errors.expenses?.[index]);
                    return (
                      <li key={field.id} className="px-2 py-1">
                        <div className="flex items-center gap-2">
                          <input
                            aria-label={`Expense ${index + 1} name`}
                            placeholder="What for? (e.g. Rent)"
                            className={ROW_NAME_CLASS}
                            aria-invalid={errors.expenses?.[index]?.label ? true : undefined}
                            {...register(`expenses.${index}.label`)}
                          />
                          <input
                            aria-label={`Expense ${index + 1} amount in DT`}
                            type="number"
                            inputMode="decimal"
                            min="0"
                            step="0.001"
                            placeholder="Amount"
                            className={`${ROW_INPUT_CLASS} w-28 shrink-0 text-right`}
                            aria-invalid={errors.expenses?.[index]?.amount ? true : undefined}
                            {...register(`expenses.${index}.amount`)}
                          />
                          <span className="text-small text-ink">DT</span>
                          <RemoveRowButton
                            label={`Remove expense ${index + 1}`}
                            onClick={() => expenses.remove(index)}
                          />
                        </div>
                        {rowError ? <p className="px-2 pb-2 text-small text-signal-over">{rowError}</p> : null}
                      </li>
                    );
                  })}
                </RowList>
              </div>

              <div className="mt-6 flex flex-col gap-2">
                <SectionLabel hint="leave empty if none">Monthly instalments</SectionLabel>
                <p className="text-small text-muted">
                  Payments due before your next payday reduce what is available to spend today.
                </p>
                <RowList addLabel="Add instalment" onAdd={() => instalments.append(EMPTY_INSTALMENT)}>
                  {instalments.fields.map((field, index) => {
                    const row = watched.instalments?.[index];
                    const monthly = toNumber(row?.monthly_amount);
                    const left = toNumber(row?.months_left);
                    const day = toNumber(row?.debit_day);
                    const ends = left >= 1 && day >= 1 ? lastPaymentMonth(day, left) : null;
                    const rowError = firstRowError(errors.instalments?.[index]);
                    const n = index + 1;
                    return (
                      <li key={field.id} className="flex flex-col gap-3 px-3 py-3">
                        <div className="flex items-center gap-2">
                          <label htmlFor={`wallet-instalment-${n}-label`} className="sr-only">
                            Instalment {n}: what is it for?
                          </label>
                          <input
                            id={`wallet-instalment-${n}-label`}
                            placeholder="What for? (e.g. Phone)"
                            className={ROW_NAME_CLASS}
                            aria-invalid={errors.instalments?.[index]?.label ? true : undefined}
                            {...register(`instalments.${index}.label`)}
                          />
                          <RemoveRowButton
                            label={`Remove instalment ${n}`}
                            onClick={() => instalments.remove(index)}
                          />
                        </div>

                        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                          <label className="flex flex-col gap-1 text-small text-ink-secondary">
                            Amount per month
                            <span className="flex items-center gap-2">
                              <input
                                type="number"
                                inputMode="decimal"
                                min="0"
                                step="0.001"
                                placeholder="120"
                                className={`${BOXED_INPUT_CLASS} text-right`}
                                aria-invalid={errors.instalments?.[index]?.monthly_amount ? true : undefined}
                                {...register(`instalments.${index}.monthly_amount`)}
                              />
                              <span className="shrink-0 text-ink">DT</span>
                            </span>
                          </label>
                          <label className="flex flex-col gap-1 text-small text-ink-secondary">
                            Paid on
                            <select
                              className={BOXED_INPUT_CLASS}
                              aria-invalid={errors.instalments?.[index]?.debit_day ? true : undefined}
                              {...register(`instalments.${index}.debit_day`)}
                            >
                              <option value="">Choose a day</option>
                              {DAYS_OF_MONTH.map((value) => (
                                <option key={value} value={value}>
                                  the {ordinal(value)} of each month
                                </option>
                              ))}
                            </select>
                          </label>
                          <label className="flex flex-col gap-1 text-small text-ink-secondary">
                            Payments left
                            <input
                              type="number"
                              inputMode="numeric"
                              min="1"
                              max="600"
                              step="1"
                              placeholder="6"
                              className={`${BOXED_INPUT_CLASS} text-right`}
                              aria-invalid={errors.instalments?.[index]?.months_left ? true : undefined}
                              {...register(`instalments.${index}.months_left`)}
                            />
                          </label>
                        </div>

                        {monthly > 0 && left >= 1 ? (
                          <p className="text-small text-muted" aria-live="polite">
                            {left} × {formatDt(monthly)} ={" "}
                            <span className="font-semibold text-ink">{formatDt(monthly * left)}</span>{" "}
                            still to pay{ends ? `, last payment in ${ends}` : ""}.
                          </p>
                        ) : null}
                        {rowError ? <p className="text-small text-signal-over">{rowError}</p> : null}
                      </li>
                    );
                  })}
                </RowList>
              </div>
            </section>
          </div>

          {/* Right column: live recalculation summary */}
          <aside className="flex min-w-0 flex-col gap-4 lg:sticky lg:top-6">
            <div className="rounded-lg bg-primary-hover p-6 text-on-primary shadow-card">
              <div className="flex items-center justify-between gap-2">
                <p className="text-heading-3">Budget Wallet</p>
                <span className="rounded-pill bg-white/15 px-3 py-1 text-small font-semibold">
                  {isDirty ? "Preview" : "Saved"}
                </span>
              </div>

              <p className="mt-4 text-small text-white/80">Available to spend</p>
              <p
                className={`font-display text-heading-1 tabular-nums ${
                  liveAvailable < 0 ? "text-signal-over-tint" : "text-on-primary"
                }`}
                aria-live="polite"
              >
                {formatDt(liveAvailable)}
              </p>

              {isDirty && savedAvailable !== null && savedAvailable !== liveAvailable ? (
                <p className="mt-1 text-small text-white/80" aria-live="polite">
                  Saved value: {formatDt(savedAvailable)}
                </p>
              ) : null}

              <hr className="my-5 border-white/25" />

              <dl className="flex flex-col gap-3 text-small">
                <div className="flex justify-between gap-3">
                  <dt className="text-white/80">Wallet balance</dt>
                  <dd className="font-semibold tabular-nums">{formatDt(balance)}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-white/80">Savings set aside</dt>
                  <dd className="font-semibold tabular-nums">−{formatDt(savings)}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-white/80">Upcoming instalments</dt>
                  <dd className="font-semibold tabular-nums">−{formatDt(upcomingInstalments)}</dd>
                </div>
                <div className="flex justify-between gap-3 pt-1">
                  <dt className="text-white/80">Monthly shopping limit</dt>
                  <dd className="font-semibold tabular-nums">
                    {limitAmount !== null ? formatDt(limitAmount) : "No limit"}
                  </dd>
                </div>
              </dl>
            </div>

            {liveAvailable < 0 ? (
              <div
                role="alert"
                className="rounded-lg border border-signal-over bg-signal-over-tint px-4 py-3 text-small text-ink"
              >
                <p className="font-semibold text-signal-over">Negative available amount</p>
                <p className="mt-1">
                  Your savings and upcoming instalments exceed your wallet balance, so every product will be Over budget.
                </p>
              </div>
            ) : null}

            {paydayExceeds ? (
              <div
                role="status"
                className="rounded-lg border border-signal-stretch bg-signal-stretch-tint px-4 py-3 text-small text-ink"
              >
                <p className="font-semibold text-signal-stretch-text">Salary top-up exceeds monthly remainder</p>
                <p className="mt-1">
                  Added on salary ({formatDt(paydayAmount)}) is higher than what&apos;s left each month ({formatDt(leftEachMonth)}).
                </p>
              </div>
            ) : null}

            <Panel>
              <h3 className="text-heading-3 text-ink">Your month at a glance</h3>
              <dl className="mt-4 flex flex-col gap-3 text-small">
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-secondary">Income</dt>
                  <dd className="font-mono text-ink tabular-nums">{formatDt(income)}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-secondary">Fixed expenses</dt>
                  <dd className="font-mono text-ink tabular-nums">− {formatDt(fixedExpenses)}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-ink-secondary">Instalments</dt>
                  <dd className="font-mono text-ink tabular-nums">− {formatDt(instalmentTotal)}</dd>
                </div>
              </dl>
              <hr className="my-5 border-line" />
              <p className="text-small font-semibold text-ink">Left each month</p>
              <p
                className={`mt-1 font-mono text-heading-2 tabular-nums ${
                  leftEachMonth < 0 ? "text-signal-over" : "text-signal-fits"
                }`}
                aria-live="polite"
              >
                {formatDt(leftEachMonth)}
              </p>
              <div className="mt-4 flex h-2 overflow-hidden rounded-pill bg-card" aria-hidden="true">
                <span className="bg-primary-hover" style={{ width: share(fixedExpenses) }} />
                <span className="bg-signal-stretch" style={{ width: share(instalmentTotal) }} />
                <span className="bg-signal-fits" style={{ width: share(Math.max(leftEachMonth, 0)) }} />
              </div>
              <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-small text-ink-secondary">
                <li className="flex items-center gap-2">
                  <span className="size-2 rounded-pill bg-primary-hover" /> Expenses
                </li>
                <li className="flex items-center gap-2">
                  <span className="size-2 rounded-pill bg-signal-stretch" /> Instalments
                </li>
                <li className="flex items-center gap-2">
                  <span className="size-2 rounded-pill bg-signal-fits" /> Left
                </li>
              </ul>
            </Panel>

            {nextTopUp && paydayAmount > 0 ? (
              <div className="flex items-center gap-4 rounded-lg border border-line bg-surface px-5 py-4">
                <span className="flex size-8 shrink-0 items-center justify-center rounded-pill bg-signal-fits-tint text-signal-fits">
                  <ArrowUpIcon className="size-4" />
                </span>
                <div>
                  <p className="text-small font-semibold text-ink">Next top-up: {nextTopUp}</p>
                  <p className="text-small text-muted">+ {formatDt(paydayAmount)} added to your wallet</p>
                </div>
              </div>
            ) : null}
          </aside>
        </div>

        <footer className="flex flex-col-reverse gap-3 border-t border-line pt-5 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-small text-muted">
            {isDirty
              ? "Save your changes to recalculate available budget and product verdicts."
              : "All changes saved."}
          </p>
          {actionControls}
        </footer>
      </PageContainer>
    </form>
  );
}
