/**
 * Retry rules for every query (set on the QueryClient):
 * - the server can't be reached (fetch threw, e.g. the API is starting or
 *   restarting): keep retrying with backoff up to 5 s, so the page recovers
 *   on its own once the API is up;
 * - a 4xx answer: no retry (it will not change, and a 401 is already handled
 *   by the auth middleware);
 * - anything else (5xx): two more tries.
 */
export function isUnreachable(error: unknown): boolean {
  // openapi-fetch lets fetch's TypeError through; API errors are plain objects.
  return error instanceof Error;
}

function statusOf(error: unknown): number | undefined {
  if (typeof error === "object" && error !== null && "status" in error) {
    const status = (error as { status?: unknown }).status;
    return typeof status === "number" ? status : undefined;
  }
  return undefined;
}

export function shouldRetry(failureCount: number, error: unknown): boolean {
  if (isUnreachable(error)) return true;
  const status = statusOf(error);
  if (status !== undefined && status >= 400 && status < 500) return false;
  return failureCount < 2;
}

export function retryDelay(attempt: number): number {
  return Math.min(1000 * 2 ** attempt, 5000);
}

/** A short reason for an error card: "Server error (500)". */
export function describeError(error: unknown): string {
  if (isUnreachable(error)) return "The BuyRight server can't be reached.";
  const status = statusOf(error);
  return status ? `The server answered with an error (${status}).` : "Something went wrong.";
}
