import { refreshSession } from "@/lib/auth/refresh";
import { clearTokens, getTokens } from "@/lib/auth/storage";
import { API_URL } from "@/lib/api/config";
import { networkError, toApiError } from "@/lib/api/errors";
import type {
  ExpenseInput,
  TopUpInput,
  WalletFinancialSummary,
  WalletInstalmentInput,
  WalletOperationResponse,
  WalletTransactionsPage,
} from "@/types/wallet";

export const walletQueryKeys = {
  transactions: ["wallet", "transactions"] as const,
};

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
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...options,
      headers: {
        ...authHeaders(),
        ...(options.headers as Record<string, string> | undefined),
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

  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }

  if (!response.ok) {
    throw toApiError(body, response.status);
  }

  return body as T;
}

export function listWalletTransactions(): Promise<WalletTransactionsPage> {
  return request<WalletTransactionsPage>("/api/v1/me/wallet/transactions");
}

export function recordTopUp(body: TopUpInput): Promise<WalletOperationResponse> {
  return request<WalletOperationResponse>("/api/v1/me/wallet/top-up", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function recordExpense(body: ExpenseInput): Promise<WalletOperationResponse> {
  return request<WalletOperationResponse>("/api/v1/me/wallet/expense", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function recordInstalment(body: WalletInstalmentInput): Promise<WalletOperationResponse> {
  return request<WalletOperationResponse>("/api/v1/me/wallet/instalment", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function deleteWalletTransaction(transactionId: number): Promise<WalletFinancialSummary> {
  return request<WalletFinancialSummary>(`/api/v1/me/wallet/transactions/${transactionId}`, {
    method: "DELETE",
  });
}
