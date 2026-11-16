
import { api } from "./client";

export async function getOnboardingProgress() {
  const { data, error } = await api.GET("/api/v1/onboarding/progress");

  if (error) {
    throw error;
  }

  return data;
}

export async function saveProfile(
  body: {
    full_name: string;
    city: string;
    phone?: string | null;
    status: "student" | "employee" | "freelance" | "other";
  },
) {
  const { data, error } = await api.PUT("/api/v1/profile", {
    body,
  });

  if (error) {
    throw error;
  }

  return data;
}

export async function saveFinances(
  body: {
    incomes: { label: string; amount: number | string }[];
    expenses?: { label: string; amount: number | string }[];
    instalments?: {
      label: string;
      monthly_amount: number | string;
      debit_day: number;
      months_count: number;
      start_date: string;
    }[];
  },
) {
  const { data, error } = await api.PUT("/api/v1/finances", {
    body,
  });

  if (error) {
    throw error;
  }

  return data;
}

export async function saveBudget(
  body: {
    starting_balance: number | string;
    payday_amount: number | string;
    payday_day: number;
    savings: number | string;
    monthly_purchase_limit: number | string;
    max_instalment: number | string;
    payment_methods?: string[];
  },
) {
  const { data, error } = await api.PUT("/api/v1/budget", {
    body,
  });

  if (error) {
    throw error;
  }

  return data;
}
