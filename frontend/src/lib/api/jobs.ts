import { API_URL } from "./config";
import { clearTokens, getTokens } from "../auth/storage";
import { refreshSession } from "../auth/refresh";
import { networkError, toApiError } from "./errors";
import type { FinancialSummary, ScrapeJob, ScrapeJobCreated, UserProfile } from "@/types/jobs";

function authHeaders(): HeadersInit {
  const token = getTokens()?.accessToken;
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  return headers;
}

async function request<T>(path: string, options: RequestInit = {}, isRetry = false): Promise<T> {
  const customHeaders = { ...(options.headers || {}) } as Record<string, string>;
  delete customHeaders["Authorization"];
  delete customHeaders["authorization"];

  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...options,
      headers: {
        ...authHeaders(),
        ...customHeaders,
      },
    });
  } catch {
    throw networkError();
  }

  if (response.status === 401 && !isRetry) {
    const outcome = await refreshSession();
    if (outcome === "refreshed") {
      return request<T>(path, options, true);
    }
    if (outcome === "rejected") {
      clearTokens();
    }
  }

  if (response.ok) {
    if (response.status === 204) {
      return null as T;
    }
    return (await response.json()) as T;
  }

  let payload: unknown = null;
  try {
    payload = await response.json();
  } catch {
    // Non-JSON response
  }
  throw toApiError(payload, response.status);
}

export async function createFirstScrape(shopIds?: number[]): Promise<ScrapeJobCreated> {
  const body = shopIds && shopIds.length > 0 ? { shop_ids: shopIds } : {};
  return request<ScrapeJobCreated>("/api/v1/jobs/first-scrape", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function getJob(jobId: number): Promise<ScrapeJob> {
  return request<ScrapeJob>(`/api/v1/jobs/${jobId}`, {
    method: "GET",
  });
}

export async function simulateJob(jobId: number): Promise<ScrapeJob> {
  return request<ScrapeJob>(`/api/v1/jobs/${jobId}/simulate`, {
    method: "POST",
  });
}

export async function listJobs(): Promise<ScrapeJob[]> {
  return request<ScrapeJob[]>("/api/v1/jobs", {
    method: "GET",
  });
}

export async function getFinancialSummary(): Promise<FinancialSummary | null> {
  try {
    return await request<FinancialSummary>("/api/v1/me/financial-summary", {
      method: "GET",
    });
  } catch {
    return null;
  }
}

export async function getProfile(): Promise<UserProfile | null> {
  try {
    // Attempt /api/v1/auth/me or similar if available, or return null
    return await request<UserProfile>("/api/v1/auth/me", {
      method: "GET",
    });
  } catch {
    return null;
  }
}

export interface ShopItem {
  id: number;
  name: string;
  slug: string;
  base_url: string;
  is_active: boolean;
}

export async function listShops(): Promise<ShopItem[]> {
  try {
    return await request<ShopItem[]>("/api/v1/catalog/shops", {
      method: "GET",
    });
  } catch {
    return [];
  }
}
