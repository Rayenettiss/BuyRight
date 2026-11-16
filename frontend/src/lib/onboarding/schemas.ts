
import { z } from "zod";

const amountField = z
  .string()
  .trim()
  .min(1, "This field is required.")
  .refine(
    (value) => Number.isFinite(Number(value)) && Number(value) >= 0,
    "Enter a valid non-negative amount.",
  )
  .transform(Number);

export const profileSchema = z.object({
  full_name: z.string().trim().min(1, "Enter your full name."),
  city: z.string().trim().min(1, "Enter your city."),
  phone: z.string().trim().optional(),
  status: z.enum(["student", "employee", "freelance", "other"]),
});

export const lineSchema = z.object({
  label: z.string().trim().min(1, "Enter a label."),
  amount: amountField,
});

export const instalmentSchema = z.object({
  label: z.string().trim().min(1, "Enter a label."),
  monthly_amount: amountField,
  debit_day: z.coerce.number().int().min(1).max(31),
  months_count: z.coerce.number().int().positive(),
  start_date: z.string().min(1, "Choose a start date."),
});

export const financesSchema = z.object({
  incomes: z.array(lineSchema).min(1, "Add at least one income."),
  expenses: z.array(lineSchema),
  instalments: z.array(instalmentSchema),
});

export const budgetSchema = z
  .object({
    starting_balance: amountField,
    payday_amount: amountField,
    payday_day: z.coerce.number().int().min(1).max(31),
    savings: amountField,
    monthly_purchase_limit: amountField,
    max_instalment: amountField,
    payment_methods: z.array(z.string()),
  })
  .refine(
    (values) =>
      values.savings <= values.starting_balance + values.payday_amount,
    {
      message: "Savings cannot exceed your available balance.",
      path: ["savings"],
    },
  );

export type ProfileValues = z.infer<typeof profileSchema>;
export type FinancesValues = z.infer<typeof financesSchema>;
export type FinancesInput = z.input<typeof financesSchema>;
export type BudgetValues = z.infer<typeof budgetSchema>;
export type BudgetInput = z.input<typeof budgetSchema>;
