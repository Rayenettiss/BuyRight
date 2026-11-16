
"use client";

import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";

import { Button } from "@/components/ui/Button";
import { FormAlert } from "@/components/auth/FormAlert";
import { TextField } from "@/components/auth/TextField";
import { saveBudget } from "@/lib/api/onboarding";
import {
  budgetSchema,
  type BudgetValues,
  type BudgetInput,
} from "@/lib/onboarding/schemas";

interface BudgetStepProps {
  onComplete: () => void;
  onSkip: () => void;
}

const PAYMENT_METHODS = [
  "Cash",
  "Credit card",
  "Debit card",
  "Bank transfer",
  "Digital wallet",
];

export function BudgetStep({ onComplete, onSkip }: BudgetStepProps) {
  const [submitError, setSubmitError] = useState("");

  const {
    control,
    register,
    handleSubmit,
    setValue,
    formState: { errors, isSubmitting },
  } = useForm<BudgetInput, unknown, BudgetValues>({
    resolver: zodResolver(budgetSchema),
    defaultValues: {
    starting_balance: "0",
    payday_amount: "0",
    payday_day: 1,
    savings: "0",
    monthly_purchase_limit: "0",
    max_instalment: "0",
    payment_methods: [],
    },
  });

const selectedMethods =
  useWatch({ control: control, name: "payment_methods" }) ?? [];
  function togglePaymentMethod(method: string) {
    const updated = selectedMethods.includes(method)
      ? selectedMethods.filter((item) => item !== method)
      : [...selectedMethods, method];

    setValue("payment_methods", updated, { shouldValidate: true });
  }

  async function onSubmit(values: BudgetValues) {
    setSubmitError("");

    try {
      await saveBudget(values);
      onComplete();
    } catch {
      setSubmitError("Unable to save your budget. Please try again.");
    }
  }

  return (
    <form onSubmit={handleSubmit(onSubmit)} className="flex flex-col gap-8">
      <div className="flex flex-col gap-2">
        <h2 className="font-display text-heading-2 text-ink">
          Set your budget
        </h2>
        <p className="text-body text-muted">
          Tell us about your available money and spending limits.
        </p>
      </div>

      {submitError ? <FormAlert message={submitError} /> : null}

      <section className="flex flex-col gap-4">
        <h3 className="text-body font-semibold text-ink">Available money</h3>

        <TextField
          id="starting_balance"
          label="Starting balance"
          type="number"
          min="0"
          step="0.01"
          {...register("starting_balance")}
          error={errors.starting_balance?.message}
        />

        <TextField
          id="payday_amount"
          label="Payday amount"
          type="number"
          min="0"
          step="0.01"
          {...register("payday_amount")}
          error={errors.payday_amount?.message}
        />

        <TextField
          id="payday_day"
          label="Payday day (1–31)"
          type="number"
          min="1"
          max="31"
          {...register("payday_day", { valueAsNumber: true })}
          error={errors.payday_day?.message}
        />

        <TextField
          id="savings"
          label="Savings"
          type="number"
          min="0"
          step="0.01"
          {...register("savings")}
          error={errors.savings?.message}
        />
      </section>

      <section className="flex flex-col gap-4">
        <h3 className="text-body font-semibold text-ink">Spending limits</h3>

        <TextField
          id="monthly_purchase_limit"
          label="Monthly purchase limit"
          type="number"
          min="0"
          step="0.01"
          {...register("monthly_purchase_limit")}
          error={errors.monthly_purchase_limit?.message}
        />

        <TextField
          id="max_instalment"
          label="Maximum monthly instalment"
          type="number"
          min="0"
          step="0.01"
          {...register("max_instalment")}
          error={errors.max_instalment?.message}
        />
      </section>

      <section className="flex flex-col gap-4">
        <h3 className="text-body font-semibold text-ink">Payment methods</h3>

        <div className="flex flex-col gap-3">
          {PAYMENT_METHODS.map((method) => (
            <label key={method} className="flex items-center gap-3 text-body text-ink">
              <input
                type="checkbox"
                checked={selectedMethods.includes(method)}
                onChange={() => togglePaymentMethod(method)}
                className="size-4 accent-primary"
              />
              {method}
            </label>
          ))}
        </div>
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


