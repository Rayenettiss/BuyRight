import { api } from "./client";
import type { components } from "@/types/api";

type OnboardingStepKey = components["schemas"]["OnboardingStepKey"];
type PreferencesReplace = components["schemas"]["PreferencesReplace"];
type Money = number | string;

/* ---------- Progress ---------- */

export async function getOnboardingProgress() {
  const { data, error } = await api.GET("/api/v1/onboarding/progress");
  if (error) throw error;
  return data;
}

export async function confirmOnboardingStep(
  stepKey: OnboardingStepKey,
  confirmAbsence = false,
) {
  const { data, error } = await api.POST(
    "/api/v1/onboarding/progress/{step_key}/confirm",
    {
      params: { path: { step_key: stepKey } },
      body: { confirm_absence: confirmAbsence },
    },
  );
  if (error) throw error;
  return data;
}

/* ---------- Step 1: profile ---------- */

export async function getProfile() {
  const { data, error } = await api.GET("/api/v1/profile");
  if (error) throw error;
  return data;
}

export async function saveProfile(body: {
  full_name: string;
  city: string;
  phone?: string | null;
  status: "student" | "employee" | "freelance" | "other";
}) {
  const { data, error } = await api.PUT("/api/v1/profile", { body });
  if (error) throw error;
  return data;
}

/* ---------- Step 2: incomes, expenses, instalments ---------- */

export async function getFinances() {
  const { data, error } = await api.GET("/api/v1/finances");
  if (error) throw error;
  return data;
}

export async function saveFinances(body: {
  incomes: { label: string; amount: Money }[];
  expenses?: { label: string; amount: Money }[];
  instalments?: {
    label: string;
    monthly_amount: Money;
    debit_day: number;
    months_count: number;
    start_date: string;
  }[];
}) {
  const { data, error } = await api.PUT("/api/v1/finances", { body });
  if (error) throw error;
  return data;
}

/* ---------- Step 3: budget ---------- */

export async function getBudget() {
  const { data, error } = await api.GET("/api/v1/budget");
  if (error) throw error;
  // null when the user has no budget yet
  return data ?? null;
}

export async function saveBudget(body: {
  starting_balance: Money;
  payday_amount: Money;
  payday_day: number;
  savings: Money;
  monthly_purchase_limit: Money;
  max_instalment: Money;
  payment_methods?: string[];
}) {
  const { data, error } = await api.PUT("/api/v1/budget", { body });
  if (error) throw error;
  return data;
}

export async function getFinancialSummary() {
  const { data, error } = await api.GET("/api/v1/me/financial-summary");
  if (error) throw error;
  return data;
}

/* ---------- Step 4: shopping preferences ---------- */

export async function getCategories() {
  const { data, error } = await api.GET("/api/v1/catalog/categories");
  if (error) throw error;
  return data;
}

export async function getPreferences() {
  const { data, error } = await api.GET("/api/v1/preferences");
  if (error) throw error;
  return data;
}

export async function savePreferences(body: PreferencesReplace) {
  const { data, error } = await api.PUT("/api/v1/preferences", { body });
  if (error) throw error;
  return data;
}

/** Every shop BuyRight supports. */
export async function getSupportedShops() {
  const { data, error } = await api.GET("/api/v1/catalog/shops");
  if (error) throw error;
  return data;
}

/** The shops this user buys from. */
export async function getMyShops() {
  const { data, error } = await api.GET("/api/v1/me/shops");
  if (error) throw error;
  return data;
}

export async function saveMyShops(shopIds: number[]) {
  const { data, error } = await api.PUT("/api/v1/me/shops", {
    body: { shop_ids: shopIds },
  });
  if (error) throw error;
  return data;
}

export async function getPastPurchases() {
  const { data, error } = await api.GET("/api/v1/me/past-purchases");
  if (error) throw error;
  return data;
}

export async function savePastPurchases(
  items: { label: string; amount?: Money | null }[],
) {
  const { data, error } = await api.PUT("/api/v1/me/past-purchases", {
    body: { items },
  });
  if (error) throw error;
  return data;
}