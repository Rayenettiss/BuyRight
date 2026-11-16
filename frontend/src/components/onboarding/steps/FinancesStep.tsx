
"use client";

import { useState } from "react";
import { useFieldArray, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";

import { Button } from "@/components/ui/Button";
import { FormAlert } from "@/components/auth/FormAlert";
import { TextField } from "@/components/auth/TextField";
import { saveFinances } from "@/lib/api/onboarding";
import {
  financesSchema,
  type FinancesValues,
  type FinancesInput,
} from "@/lib/onboarding/schemas";

interface FinancesStepProps {
  onComplete: () => void;
  onSkip: () => void;
}

export function FinancesStep({ onComplete, onSkip }: FinancesStepProps) {
  const [submitError, setSubmitError] = useState("");

  const {
    control,
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FinancesInput, unknown, FinancesValues>({
    resolver: zodResolver(financesSchema),
    defaultValues: {
      incomes: [{ label: "", amount: "" }],
      expenses: [],
      instalments: [],
    },
  });

  const incomes = useFieldArray({ control, name: "incomes" });
  const expenses = useFieldArray({ control, name: "expenses" });
  const instalments = useFieldArray({ control, name: "instalments" });

  async function onSubmit(values: FinancesValues) {
    setSubmitError("");

    try {
      await saveFinances(values);
      onComplete();
    } catch {
      setSubmitError("Unable to save your financial information. Please try again.");
    }
  }

  return (
    <form onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-8">
      <div className="flex flex-col gap-2">
        <h2 className="font-display text-heading-2 text-ink">
          Your incomes and expenses
        </h2>
        <p className="text-body text-muted">
          Add your regular income and expenses to help us understand your finances.
        </p>
      </div>

      {submitError ? <FormAlert message={submitError} /> : null}

      <section className="flex flex-col gap-4">
        <h3 className="text-body font-semibold text-ink">Incomes</h3>

        {incomes.fields.map((field, index) => (
          <div key={field.id} className="flex flex-col gap-3 rounded-md border border-line bg-surface p-4">
            <TextField
              id={`income-label-${index}`}
              label="Income source"
              placeholder="e.g. Salary, allowance"
              {...register(`incomes.${index}.label`)}
              error={errors.incomes?.[index]?.label?.message}
            />
            <TextField
              id={`income-amount-${index}`}
              label="Amount"
              type="number"
              min="0"
              step="0.01"
              placeholder="0.00"
              {...register(`incomes.${index}.amount`)}
              error={errors.incomes?.[index]?.amount?.message}
            />
            {incomes.fields.length > 1 ? (
              <button
                type="button"
                onClick={() => incomes.remove(index)}
                className="self-start text-sm text-muted hover:text-ink"
              >
                Remove income
              </button>
            ) : null}
          </div>
        ))}

        <button
          type="button"
          onClick={() => incomes.append({ label: "", amount: "" })}
          className="self-start text-sm font-semibold text-primary hover:underline"
        >
          + Add income
        </button>
        {typeof errors.incomes?.message === "string" ? (
          <p role="alert" className="text-sm text-ink">{errors.incomes.message}</p>
        ) : null}
      </section>

      <section className="flex flex-col gap-4">
        <h3 className="text-body font-semibold text-ink">Fixed expenses</h3>

        {expenses.fields.map((field, index) => (
          <div key={field.id} className="flex flex-col gap-3 rounded-md border border-line bg-surface p-4">
            <TextField
              id={`expense-label-${index}`}
              label="Expense"
              placeholder="e.g. Rent, transport"
              {...register(`expenses.${index}.label`)}
              error={errors.expenses?.[index]?.label?.message}
            />
            <TextField
              id={`expense-amount-${index}`}
              label="Amount"
              type="number"
              min="0"
              step="0.01"
              placeholder="0.00"
              {...register(`expenses.${index}.amount`)}
              error={errors.expenses?.[index]?.amount?.message}
            />
            <button
              type="button"
              onClick={() => expenses.remove(index)}
              className="self-start text-sm text-muted hover:text-ink"
            >
              Remove expense
            </button>
          </div>
        ))}

        <button
          type="button"
          onClick={() => expenses.append({ label: "", amount: "" })}
          className="self-start text-sm font-semibold text-primary hover:underline"
        >
          + Add expense
        </button>
      </section>

      <section className="flex flex-col gap-4">
        <h3 className="text-body font-semibold text-ink">Instalments</h3>

        {instalments.fields.map((field, index) => (
          <div key={field.id} className="flex flex-col gap-3 rounded-md border border-line bg-surface p-4">
            <TextField
              id={`instalment-label-${index}`}
              label="Instalment"
              placeholder="e.g. Phone, laptop"
              {...register(`instalments.${index}.label`)}
              error={errors.instalments?.[index]?.label?.message}
            />
            <TextField
              id={`instalment-amount-${index}`}
              label="Monthly amount"
              type="number"
              min="0"
              step="0.01"
              placeholder="0.00"
              {...register(`instalments.${index}.monthly_amount`)}
              error={errors.instalments?.[index]?.monthly_amount?.message}
            />
            <TextField
              id={`instalment-day-${index}`}
              label="Debit day (1–31)"
              type="number"
              min="1"
              max="31"
              {...register(`instalments.${index}.debit_day`, { valueAsNumber: true })}
              error={errors.instalments?.[index]?.debit_day?.message}
            />
            <TextField
              id={`instalment-months-${index}`}
              label="Number of months"
              type="number"
              min="1"
              {...register(`instalments.${index}.months_count`, { valueAsNumber: true })}
              error={errors.instalments?.[index]?.months_count?.message}
            />
            <TextField
              id={`instalment-date-${index}`}
              label="Start date"
              type="date"
              {...register(`instalments.${index}.start_date`)}
              error={errors.instalments?.[index]?.start_date?.message}
            />
            <button
              type="button"
              onClick={() => instalments.remove(index)}
              className="self-start text-sm text-muted hover:text-ink"
            >
              Remove instalment
            </button>
          </div>
        ))}

        <button
          type="button"
          onClick={() =>
            instalments.append({
              label: "",
              monthly_amount: "",
              debit_day: 1,
              months_count: 1,
              start_date: "",
            })
          }
          className="self-start text-sm font-semibold text-primary hover:underline"
        >
          + Add instalment
        </button>
      </section>

      <div className="flex flex-col gap-3">
        <Button type="submit" loading={isSubmitting}>
          Continue
        </Button>
        <button
          type="button"
          onClick={onSkip}
          disabled={isSubmitting}
          className="text-body text-muted transition-colors hover:text-ink disabled:opacity-60"
        >
          Skip for now
        </button>
      </div>
    </form>
  );
}
