"use client";

import { useState } from "react";

import { describeError, isUnreachable } from "@/lib/api/retry";
import { useAuth } from "@/lib/auth/useAuth";

interface ConnectionProblemProps {
  /** The error, or the latest failure while TanStack Query keeps retrying. */
  error: unknown;
  /** Still retrying on its own (the server can't be reached yet). */
  retrying: boolean;
  onRetry: () => void;
}

/**
 * Shown instead of a page when the account can't be loaded. While the server
 * is unreachable the query keeps retrying, so the page comes back on its own
 * when the API is up. "Sign out" is always there as a way out (a saved login
 * from another database, a stuck session...).
 */
export function ConnectionProblem({ error, retrying, onRetry }: ConnectionProblemProps) {
  const { logout } = useAuth();
  const [signingOut, setSigningOut] = useState(false);
  const unreachable = isUnreachable(error);

  return (
    <main className="flex min-h-dvh items-center justify-center bg-page p-6">
      <section
        role="alert"
        aria-live="polite"
        className="flex w-full max-w-md flex-col gap-4 rounded-lg border border-line bg-surface p-8"
      >
        <h1 className="font-display text-heading-3 text-ink">
          {unreachable ? "Can't reach BuyRight" : "We couldn't load your account"}
        </h1>
        <p className="text-body text-ink-secondary">
          {unreachable
            ? "The server isn't answering. If you just started it, wait a moment: this page reconnects on its own."
            : describeError(error)}
        </p>
        {retrying ? (
          <p className="flex items-center gap-2 text-small text-muted">
            <span className="size-2 animate-pulse rounded-pill bg-primary motion-reduce:animate-none" aria-hidden="true" />
            Trying again…
          </p>
        ) : null}
        <div className="flex flex-wrap items-center gap-4 pt-2">
          <button
            type="button"
            onClick={onRetry}
            className="rounded-md bg-primary-hover px-5 py-2.5 text-body font-semibold text-surface hover:bg-primary"
          >
            Try again
          </button>
          <button
            type="button"
            disabled={signingOut}
            onClick={() => {
              setSigningOut(true);
              void logout();
            }}
            className="text-body font-semibold text-primary hover:underline disabled:opacity-60"
          >
            Sign out
          </button>
        </div>
      </section>
    </main>
  );
}
