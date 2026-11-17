"use client";

import { useEffect, useState } from "react";
import { useFieldArray, useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { getBudget, getFinances, saveBudget, saveFinances } from "@/lib/api/onboarding";
import {
  DAYS_OF_MONTH,
  formatDT,
  monthsLeft,
  ordinal,
  toInput,
  toNumber,
} from "@/lib/onboarding/format";
import {
  financesSchema,
  type FinancesInput,
  type FinancesValues,
} from "@/lib/onboarding/schemas";
import type { OnboardingStepKey, StepProps } from "@/lib/onboarding/types";
import {
  MoneyField,
  Panel,
  ROW_INPUT_CLASS,
  RemoveRowButton,
  RowList,
  SectionLabel,
  SelectField,
  StepFooter,
  StepLoadState,
  StepShell,
  firstRowError,
} from "../ui";

export const FINANCES_KEY = ["onboarding", "finances"];
export const BUDGET_KEY = ["onboarding", "budget"];

const SALARY_LABEL = "Salary";
const OTHER_INCOME_LABEL = "Other income";

const EMPTY_EXPENSE = { label: "", amount: "" };

function emptyInstalment() {
  return {
    label: "",
    monthly_amount: "",
    debit_day: 1,
    months_count: 1,
    start_date: new Date().toISOString().slice(0, 10),
  };
}

export function FinancesStep({ onComplete, onBack, onSkip }: StepProps) {
  const queryClient = useQueryClient();
  const [submitError, setSubmitError] = useState("");

  const financesQuery = useQuery({ queryKey: FINANCES_KEY, queryFn: getFinances });
  const budgetQuery = useQuery({ queryKey: BUDGET_KEY, queryFn: getBudget });

  const {
    control,
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<FinancesInput, unknown, FinancesValues>({
    resolver: zodResolver(financesSchema),
    defaultValues: {
      monthly_income: "",
      other_income: "",
      salary_day: "",
      expenses: [],
      instalments: [],
    },
  });

  const expenses = useFieldArray({ control, name: "expenses" });
  const instalments = useFieldArray({ control, name: "instalments" });

  // Pre-fill once both saved finances and budget (salary day) are loaded.
  useEffect(() => {
    const finances = financesQuery.data;
    if (!finances || budgetQuery.data === undefined) return;

    // The design has one monthly income + "other income"; older data may hold
    // several incomes, so the salary is the "Salary" line (or the first one)
    // and everything else is added up as other income.
    const salary =
      finances.incomes.find((income) => income.label === SALARY_LABEL) ?? finances.incomes[0];
    const other = finances.incomes
      .filter((income) => income !== salary)
      .reduce((sum, income) => sum + toNumber(income.amount), 0);

    reset({
      monthly_income: toInput(salary?.amount),
      other_income: other > 0 ? String(other) : "",
      salary_day: budgetQuery.data?.payday_day ?? "",
      expenses: finances.expenses.map((item) => ({ label: item.label, amount: toInput(item.amount) })),
      instalments: finances.instalments.map((item) => ({
        label: item.label,
        monthly_amount: toInput(item.monthly_amount),
        debit_day: item.debit_day,
        months_count: item.months_count,
        start_date: item.start_date,
      })),
    });
  }, [financesQuery.data, budgetQuery.data, reset]);

  // Live "Your month at a glance" numbers.
  const watched = useWatch({ control });
  const income = toNumber(watched.monthly_income) + toNumber(watched.other_income);
  const fixedExpenses = (watched.expenses ?? []).reduce((sum, item) => sum + toNumber(item?.amount), 0);
  const instalmentTotal = (watched.instalments ?? []).reduce(
    (sum, item) => sum + toNumber(item?.monthly_amount),
    0,
  );
  const left = income - fixedExpenses - instalmentTotal;
  const share = (value: number) => (income > 0 ? `${Math.min(100, (value / income) * 100)}%` : "0%");

  async function onSubmit(values: FinancesValues) {
    setSubmitError("");
    try {
      await saveFinances({
        incomes: [
          { label: SALARY_LABEL, amount: values.monthly_income },
          ...(values.other_income ? [{ label: OTHER_INCOME_LABEL, amount: values.other_income }] : []),
        ],
        expenses: values.expenses,
        instalments: values.instalments,
      });

      // The salary day lives on the budget: keep the rest of the budget as it
      // is (or start one, using the salary as the amount added on payday).
      const budget = budgetQuery.data;
      await saveBudget({
        starting_balance: budget?.starting_balance ?? 0,
        payday_amount: budget?.payday_amount ?? values.monthly_income,
        payday_day: values.salary_day,
        savings: budget?.savings ?? 0,
        monthly_purchase_limit: budget?.monthly_purchase_limit ?? 0,
        max_instalment: budget?.max_instalment ?? 0,
        payment_methods: budget?.payment_methods ?? [],
      });

      await queryClient.invalidateQueries({ queryKey: ["onboarding"] });

      const absent: OnboardingStepKey[] = [];
      if (values.expenses.length === 0) absent.push("expenses");
      if (values.instalments.length === 0) absent.push("instalments");
      onComplete({ absent });
    } catch {
      setSubmitError("Unable to save your incomes and expenses. Please try again.");
    }
  }

  if (financesQuery.isPending || budgetQuery.isPending || financesQuery.isError || budgetQuery.isError) {
    return (
      <StepLoadState
        failed={financesQuery.isError || budgetQuery.isError}
        onRetry={() => {
          void financesQuery.refetch();
          void budgetQuery.refetch();
        }}
      />
    );
  }

  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate>
      <StepShell
        title="Your income and expenses"
        subtitle="This shows us what you really have left each month."
        error={submitError}
        aside={
          <Panel>
            <h3 className="text-heading-3 text-ink">Your month at a glance</h3>
            <dl className="mt-4 flex flex-col gap-3 text-small">
              <div className="flex justify-between">
                <dt className="text-ink-secondary">Income</dt>
                <dd className="font-mono text-ink">{formatDT(income)}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-ink-secondary">Fixed expenses</dt>
                <dd className="font-mono text-ink">− {formatDT(fixedExpenses)}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-ink-secondary">Instalments</dt>
                <dd className="font-mono text-ink">− {formatDT(instalmentTotal)}</dd>
              </div>
            </dl>
            <hr className="my-5 border-line" />
            <p className="text-small font-semibold text-ink">Left each month</p>
            <p
              className={`mt-1 font-mono text-heading-1 ${left < 0 ? "text-signal-over" : "text-signal-fits"}`}
              aria-live="polite"
            >
              {formatDT(left)}
            </p>
            <div className="mt-4 flex h-2 overflow-hidden rounded-pill bg-card" aria-hidden="true">
              <span className="bg-primary-hover" style={{ width: share(fixedExpenses) }} />
              <span className="bg-signal-stretch" style={{ width: share(instalmentTotal) }} />
              <span className="bg-signal-fits" style={{ width: share(Math.max(left, 0)) }} />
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
            <p className="mt-3 text-small text-muted">This updates as you type.</p>
          </Panel>
        }
        footer={<StepFooter onBack={onBack} onSkip={onSkip} submitting={isSubmitting} />}
      >
        <div className="grid gap-4 sm:grid-cols-3">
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
          <SelectField id="salary_day" label="Salary day" {...register("salary_day")} error={errors.salary_day?.message}>
            <option value="">Choose a day</option>
            {DAYS_OF_MONTH.map((day) => (
              <option key={day} value={day}>
                {ordinal(day)} of each month
              </option>
            ))}
          </SelectField>
        </div>

        <section className="flex flex-col gap-2">
          <SectionLabel hint="leave empty if none">Fixed monthly expenses</SectionLabel>
          <RowList addLabel="Add expense" onAdd={() => expenses.append(EMPTY_EXPENSE)}>
            {expenses.fields.map((field, index) => {
              const rowError = firstRowError(errors.expenses?.[index]);
              return (
                <li key={field.id} className="px-2 py-1">
                  <div className="flex items-center gap-2">
                    <input
                      aria-label={`Expense ${index + 1} name`}
                      placeholder="Rent"
                      className={`${ROW_INPUT_CLASS} flex-1 font-semibold`}
                      aria-invalid={errors.expenses?.[index]?.label ? true : undefined}
                      {...register(`expenses.${index}.label`)}
                    />
                    <input
                      aria-label={`Expense ${index + 1} amount in DT`}
                      type="number"
                      inputMode="decimal"
                      min="0"
                      step="0.001"
                      placeholder="0"
                      className={`${ROW_INPUT_CLASS} w-24 text-right`}
                      aria-invalid={errors.expenses?.[index]?.amount ? true : undefined}
                      {...register(`expenses.${index}.amount`)}
                    />
                    <span className="text-small text-ink">DT</span>
                    <RemoveRowButton label={`Remove expense ${index + 1}`} onClick={() => expenses.remove(index)} />
                  </div>
                  {rowError ? <p className="px-2 pb-2 text-small text-signal-over">{rowError}</p> : null}
                </li>
              );
            })}
          </RowList>
        </section>

        <section className="flex flex-col gap-2">
          <SectionLabel hint="leave empty if none">Monthly instalments</SectionLabel>
          <RowList addLabel="Add instalment" onAdd={() => instalments.append(emptyInstalment())}>
            {instalments.fields.map((field, index) => {
              const row = watched.instalments?.[index];
              const remaining = monthsLeft(toNumber(row?.months_count), String(row?.start_date ?? ""));
              const rowError = firstRowError(errors.instalments?.[index]);
              return (
                <li key={field.id} className="flex flex-col gap-1 px-2 py-2">
                  <div className="flex items-center gap-2">
                    <input
                      aria-label={`Instalment ${index + 1} name`}
                      placeholder="Phone"
                      className={`${ROW_INPUT_CLASS} flex-1 font-semibold`}
                      aria-invalid={errors.instalments?.[index]?.label ? true : undefined}
                      {...register(`instalments.${index}.label`)}
                    />
                    {remaining !== null ? (
                      <span className="hidden shrink-0 text-small text-muted sm:inline">
                        {remaining} {remaining === 1 ? "month" : "months"} left
                      </span>
                    ) : null}
                    <input
                      aria-label={`Instalment ${index + 1} monthly amount in DT`}
                      type="number"
                      inputMode="decimal"
                      min="0"
                      step="0.001"
                      placeholder="0"
                      className={`${ROW_INPUT_CLASS} w-24 text-right`}
                      aria-invalid={errors.instalments?.[index]?.monthly_amount ? true : undefined}
                      {...register(`instalments.${index}.monthly_amount`)}
                    />
                    <span className="shrink-0 text-small text-ink">DT / month</span>
                    <RemoveRowButton label={`Remove instalment ${index + 1}`} onClick={() => instalments.remove(index)} />
                  </div>
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1 px-2 text-small text-muted">
                    <label className="flex items-center gap-2">
                      Months
                      <input
                        type="number"
                        min="1"
                        className={`${ROW_INPUT_CLASS} h-8 w-16`}
                        {...register(`instalments.${index}.months_count`)}
                      />
                    </label>
                    <label className="flex items-center gap-2">
                      Debit day
                      <input
                        type="number"
                        min="1"
                        max="31"
                        className={`${ROW_INPUT_CLASS} h-8 w-16`}
                        {...register(`instalments.${index}.debit_day`)}
                      />
                    </label>
                    <label className="flex items-center gap-2">
                      Started
                      <input
                        type="date"
                        className={`${ROW_INPUT_CLASS} h-8 w-40`}
                        {...register(`instalments.${index}.start_date`)}
                      />
                    </label>
                  </div>
                  {rowError ? <p className="px-2 text-small text-signal-over">{rowError}</p> : null}
                </li>
              );
            })}
          </RowList>
        </section>
      </StepShell>
    </form>
  );
}