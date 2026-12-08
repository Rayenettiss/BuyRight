import { z } from "zod";

import {
  amountField,
  dayField,
  expenseSchema,
  instalmentSchema,
  optionalAmountField,
} from "@/lib/onboarding/schemas";

export const walletSchema = z
  .object({
    starting_balance: amountField,
    payday_amount: amountField,
    payday_day: dayField,
    savings: amountField,
    monthly_purchase_limit: optionalAmountField,
    max_instalment: amountField,
    payment_methods: z.array(z.string()),
    monthly_income: amountField,
    other_income: optionalAmountField,
    expenses: z.array(expenseSchema),
    instalments: z.array(instalmentSchema),
  })
  .refine((values) => values.savings <= values.starting_balance + values.payday_amount, {
    message: "Savings can't be more than your balance plus your salary.",
    path: ["savings"],
  });

export type WalletInput = z.input<typeof walletSchema>;
export type WalletValues = z.output<typeof walletSchema>;
