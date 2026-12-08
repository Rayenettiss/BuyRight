import { z } from "zod";

/* ---------- Shared fields ---------- */

/** Required amount typed in an <input type="number"> (a string), 0 or more. */
export const amountField = z
  .string()
  .trim()
  .min(1, "This field is required.")
  .refine(
    (value) => Number.isFinite(Number(value)) && Number(value) >= 0,
    "Enter an amount of 0 or more.",
  )
  .transform(Number);

/** Required amount above 0 (the backend only counts these steps as done then). */
const positiveAmountField = z
  .string()
  .trim()
  .min(1, "This field is required.")
  .refine(
    (value) => Number.isFinite(Number(value)) && Number(value) > 0,
    "Enter an amount above 0.",
  )
  .transform(Number);

/** Optional amount: empty -> null. */
export const optionalAmountField = z
  .string()
  .trim()
  .refine(
    (value) => value === "" || (Number.isFinite(Number(value)) && Number(value) >= 0),
    "Enter an amount of 0 or more.",
  )
  .transform((value) => (value === "" ? null : Number(value)));

export const dayField = z.coerce
  .number({ message: "Pick a day." })
  .int("Pick a day.")
  .min(1, "Pick a day between 1 and 31.")
  .max(31, "Pick a day between 1 and 31.");

/* ---------- Step 1: profile ---------- */

export const STATUSES = [
  { value: "student", label: "Student" },
  { value: "employee", label: "Employee" },
  { value: "freelance", label: "Freelancer" },
  { value: "other", label: "Other" },
] as const;

export const profileSchema = z.object({
  first_name: z.string().trim().min(1, "Enter your first name.").max(60, "Keep it under 60 characters."),
  last_name: z.string().trim().min(1, "Enter your last name.").max(59, "Keep it under 59 characters."),
  city: z.string().trim().min(1, "Enter your city or governorate.").max(80, "Keep it under 80 characters."),
  phone: z.string().trim().max(20, "Keep it under 20 characters."),
  status: z.enum(["student", "employee", "freelance", "other"]),
});

export type ProfileInput = z.input<typeof profileSchema>;
export type ProfileValues = z.output<typeof profileSchema>;

/* ---------- Step 2: incomes & expenses ---------- */

export const expenseSchema = z.object({
  label: z.string().trim().min(1, "Name this expense.").max(100, "Keep it under 100 characters."),
  amount: positiveAmountField,
});

/** What people know about an instalment: what for, how much, which day, how many left. */
export const instalmentSchema = z.object({
  label: z.string().trim().min(1, "Name this instalment.").max(100, "Keep it under 100 characters."),
  monthly_amount: positiveAmountField,
  debit_day: dayField,
  months_left: z.coerce
    .number({ message: "How many payments are left?" })
    .int("Whole months only.")
    .min(1, "At least 1 payment left.")
    .max(600, "That's more than 50 years."),
});

export const financesSchema = z.object({
  // 0 is allowed: a student without income still fills this screen.
  monthly_income: amountField,
  other_income: optionalAmountField,
  salary_day: dayField,
  expenses: z.array(expenseSchema),
  instalments: z.array(instalmentSchema),
});

export type FinancesInput = z.input<typeof financesSchema>;
export type FinancesValues = z.output<typeof financesSchema>;

/* ---------- Step 3: budget ---------- */

export const PAYMENT_METHODS = [
  { value: "cash_on_delivery", label: "Cash on delivery" },
  { value: "card", label: "Card" },
  { value: "instalments", label: "Instalments" },
] as const;

/** How the monthly shopping limit is set: a fixed amount, or a share of the money available to spend (rule 2). */
export const LIMIT_MODES = [
  { value: "fixed", label: "Fixed amount" },
  { value: "percent", label: "% of what you can spend" },
] as const;

/** Optional percentage typed in an <input type="number">: empty -> null, else 1 to 100. */
const optionalPercentField = z
  .string()
  .trim()
  .refine(
    (value) => value === "" || (Number.isFinite(Number(value)) && Number(value) > 0 && Number(value) <= 100),
    "Enter a percentage between 1 and 100.",
  )
  .transform((value) => (value === "" ? null : Number(value)));

export const budgetSchema = z
  .object({
    starting_balance: amountField,
    // 0 is allowed: nothing is added to the wallet on payday.
    payday_amount: amountField,
    payday_day: dayField,
    savings: amountField,
    // "off": no monthly limit; the amount and percentage stay saved for later.
    monthly_limit_mode: z.enum(["off", "fixed", "percent"]),
    // Used when the mode is "fixed" (kept, but ignored, when the limit is off).
    monthly_purchase_limit: optionalAmountField,
    monthly_limit_percent: optionalPercentField,
    max_instalment: amountField,
    payment_methods: z.array(z.string()),
  })
  .refine((values) => values.savings <= values.starting_balance + values.payday_amount, {
    message: "Savings can't be more than your balance plus your salary.",
    path: ["savings"],
  })
  .refine((values) => values.monthly_limit_mode !== "percent" || values.monthly_limit_percent !== null, {
    message: "Choose a percentage.",
    path: ["monthly_limit_percent"],
  })
  .refine((values) => values.monthly_limit_mode !== "fixed" || values.monthly_purchase_limit !== null, {
    message: "Enter an amount, or turn the monthly limit off.",
    path: ["monthly_purchase_limit"],
  });

export type BudgetInput = z.input<typeof budgetSchema>;
export type BudgetValues = z.output<typeof budgetSchema>;

/* ---------- Step 4: shopping preferences ---------- */

export const wantedProductSchema = z
  .object({
    label: z.string().trim().min(1, "Describe the product.").max(150, "Keep it under 150 characters."),
    price_min: optionalAmountField,
    price_max: optionalAmountField,
  })
  .refine(
    (product) =>
      product.price_min === null ||
      product.price_max === null ||
      product.price_min <= product.price_max,
    { message: "The max price must be at least the min price.", path: ["price_max"] },
  );

export const pastPurchaseSchema = z.object({
  label: z.string().trim().min(1, "Describe the product.").max(150, "Keep it under 150 characters."),
  amount: optionalAmountField,
});

export const preferencesSchema = z
  .object({
    categories: z.array(z.number().int().positive()),
    /** Categories the user typed; the server creates the ones that don't exist yet. */
    new_categories: z.array(z.string().trim().min(2).max(60)).max(10),
    wanted_products: z.array(wantedProductSchema),
    past_purchases: z.array(pastPurchaseSchema),
    shop_ids: z.array(z.number().int().positive()).min(1, "Pick at least one shop to scan."),
  })
  .refine((values) => values.categories.length + values.new_categories.length > 0, {
    path: ["categories"],
    message: "Pick at least one category.",
  });

export type PreferencesInput = z.input<typeof preferencesSchema>;
export type PreferencesValues = z.output<typeof preferencesSchema>;