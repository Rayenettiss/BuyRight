import { api } from "./client";
import type { components } from "@/types/api";

type SetupSection = components["schemas"]["SetupSection"];
type ShoppingIn = components["schemas"]["ShoppingIn"];
type Money = number | string;

/* ---------- Setup state ---------- */

/** Each section's status, the next one, finished date and readiness. */
export async function getSetup() {
  const { data, error } = await api.GET("/api/v1/me/onboarding");
  if (error) throw error;
  return data;
}

/** "Skip for now" (not allowed on the profile). */
export async function skipSection(section: SetupSection) {
  const { data, error } = await api.POST("/api/v1/me/onboarding/{section}/skip", {
    params: { path: { section } },
  });
  if (error) throw error;
  return data;
}

/** The user leaves the last screen (Continue or Skip). Needs the profile. */
export async function finishSetup() {
  const { data, error } = await api.POST("/api/v1/me/onboarding/finish");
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
  /** Months left counts this month's payment if its day has not come yet. */
  instalments?: { label: string; monthly_amount: Money; debit_day: number; months_left: number }[];
  /** Stored on the budget; the rest of the budget is not touched. */
  salary_day?: number | null;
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
  monthly_purchase_limit?: Money | null;
  monthly_limit_mode: "off" | "fixed" | "percent";
  monthly_limit_percent?: Money | null;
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

/** Categories, wanted products, shops and past purchases: all saved, or nothing. */
export async function saveShopping(body: ShoppingIn) {
  const { data, error } = await api.PUT("/api/v1/me/shopping", { body });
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

export async function getPastPurchases() {
  const { data, error } = await api.GET("/api/v1/me/past-purchases");
  if (error) throw error;
  return data;
}
