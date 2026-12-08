"use client";

import { useEffect, useState } from "react";
import { useFieldArray, useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { getFinances, saveFinances } from "@/lib/api/onboarding";
import {
  DAYS_OF_MONTH,
  formatDT,
  lastPaymentMonth,
  ordinal,
  toInput,
  toNumber,
} from "@/lib/onboarding/format";
import { FINANCES_KEY } from "@/lib/onboarding/keys";
import {
  financesSchema,
  type FinancesInput,
  type FinancesValues,
} from "@/lib/onboarding/schemas";
import type { StepProps } from "@/lib/onboarding/types";
import { refreshAfterBudgetChange } from "@/lib/budget/refresh";
import {
  MoneyField,
  Panel,
  ROW_INPUT_CLASS,
  ROW_NAME_CLASS,
  RemoveRowButton,
  RowList,
  SectionLabel,
  SelectField,
  EditFooter,
  StepFooter,
  StepLoadState,
  StepShell,
  firstRowError,
} from "../ui";


const SALARY_LABEL = "Salary";
const OTHER_INCOME_LABEL = "Other income";

const EMPTY_EXPENSE = { label: "", amount: "" };

const EMPTY_INSTALMENT = { label: "", monthly_amount: "", debit_day: "", months_left: "" };

// Inside an instalment card the inputs need a visible box (the row style is borderless).
const BOXED_INPUT_CLASS =
  "h-10 w-full min-w-0 rounded-sm border border-line bg-surface px-3 text-small text-ink placeholder:text-muted hover:border-primary focus-visible:border-focus focus-visible:outline-none aria-invalid:border-signal-over";

export function FinancesStep({ onComplete, onBack, onSkip, editing = false }: StepProps) {
  const queryClient = useQueryClient();
  const [submitError, setSubmitError] = useState("");

  const financesQuery = useQuery({ queryKey: FINANCES_KEY, queryFn: getFinances });

  const {
    control,
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting, isDirty },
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

  // Pre-fill once the saved finances (with the salary day) are loaded.
  useEffect(() => {
    const finances = financesQuery.data;
    if (!finances) return;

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
      salary_day: finances.salary_day ?? "",
      expenses: finances.expenses.map((item) => ({ label: item.label, amount: toInput(item.amount) })),
      instalments: finances.instalments.map((item) => ({
        label: item.label,
        monthly_amount: toInput(item.monthly_amount),
        debit_day: item.debit_day,
        months_left: item.months_left,
      })),
    });
  }, [financesQuery.data, reset]);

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
      // One request: incomes, expenses, instalments and the salary day. The rest
      // of the budget (limits, max instalment) is only set on the budget screen.
      await saveFinances({
        incomes: [
          { label: SALARY_LABEL, amount: values.monthly_income },
          ...(values.other_income ? [{ label: OTHER_INCOME_LABEL, amount: values.other_income }] : []),
        ],
        expenses: values.expenses,
        instalments: values.instalments,
        salary_day: values.salary_day,
      });
      // Header amount and every verdict follow the new figures (rule 5).
      await refreshAfterBudgetChange(queryClient);
      onComplete();
    } catch {
      setSubmitError("Unable to save your incomes and expenses. Please try again.");
    }
  }

  if (financesQuery.isPending || financesQuery.isError) {
    return <StepLoadState failed={financesQuery.isError} onRetry={() => void financesQuery.refetch()} />;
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
        footer={
          editing ? (
            <EditFooter submitting={isSubmitting} dirty={isDirty} onDiscard={() => reset()} />
          ) : (
            <StepFooter onBack={onBack} onSkip={onSkip} submitting={isSubmitting} />
          )
        }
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
          <p className="text-small text-muted">
            Something you pay every month for a set time (a phone, a loan, a laptop). Count the payments still to
            make, including this month&apos;s if it hasn&apos;t been taken yet.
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
                    <label htmlFor={`instalment-${n}-label`} className="sr-only">
                      Instalment {n}: what is it for?
                    </label>
                    <input
                      id={`instalment-${n}-label`}
                      placeholder="What for? (e.g. Phone)"
                      className={ROW_NAME_CLASS}
                      aria-invalid={errors.instalments?.[index]?.label ? true : undefined}
                      {...register(`instalments.${index}.label`)}
                    />
                    <RemoveRowButton label={`Remove instalment ${n}`} onClick={() => instalments.remove(index)} />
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
                      {left} × {formatDT(monthly)} = <span className="font-semibold text-ink">{formatDT(monthly * left)}</span>{" "}
                      still to pay{ends ? `, last payment in ${ends}` : ""}.
                    </p>
                  ) : null}
                  {rowError ? <p className="text-small text-signal-over">{rowError}</p> : null}
                </li>
              );
            })}
          </RowList>
        </section>
      </StepShell>
    </form>
  );
}