"use client";

import { useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";

import { LogoutButton } from "@/components/app/LogoutButton";
import { getOnboardingProgress } from "@/lib/api/onboarding";
import { useOnboardingSeen } from "@/lib/onboarding/seen";

export default function HomePage() {
  const router = useRouter();
  const seenOnboarding = useOnboardingSeen();

  const { data: progress, isLoading, isError, refetch } = useQuery({
    queryKey: ["onboarding-progress"],
    queryFn: getOnboardingProgress,
  });

  // New users go through the wizard first. Users who have been through it
  // (even skipping steps) get in, with a banner to finish later.
  const mustOnboard = progress !== undefined && !progress.is_complete && !seenOnboarding;

  useEffect(() => {
    if (mustOnboard) router.replace("/onboarding");
  }, [mustOnboard, router]);

  if (isLoading || mustOnboard) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-page p-6">
        <p className="text-body text-muted">Loading your account…</p>
      </main>
    );
  }

  if (isError || !progress) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-page p-6">
        <section className="flex w-full max-w-md flex-col gap-4 rounded-lg border border-line bg-surface p-8">
          <h1 className="font-display text-heading-2 text-ink">Unable to load your account</h1>
          <p className="text-body text-muted">We could not retrieve your onboarding progress.</p>
          <button
            type="button"
            onClick={() => void refetch()}
            className="text-body font-semibold text-primary hover:underline"
          >
            Try again
          </button>
          <LogoutButton />
        </section>
      </main>
    );
  }

  return (
    <main className="flex min-h-screen flex-1 flex-col items-center justify-center gap-6 bg-page p-6">
      {!progress.is_complete ? (
        <div
          role="status"
          className="flex w-full max-w-md flex-col gap-3 rounded-lg border border-signal-stretch bg-signal-stretch-tint p-5 sm:flex-row sm:items-center sm:justify-between"
        >
          <div>
            <p className="text-body font-semibold text-ink">Finish your setup</p>
            <p className="text-small text-ink-secondary">
              {progress.completed_steps} of {progress.total_steps} parts done. Your results get better
              once your profile is complete.
            </p>
          </div>
          <Link
            href="/onboarding"
            className="inline-flex h-10 shrink-0 items-center justify-center rounded-md bg-primary-hover px-5 text-small font-semibold text-on-primary hover:bg-ink"
          >
            Continue setup
          </Link>
        </div>
      ) : null}

      <section className="flex w-full max-w-md flex-col gap-6 rounded-lg border border-line bg-surface p-8">
        <h1 className="font-display text-heading-2 text-ink">You are signed in</h1>
        <p className="text-body text-muted">
          Welcome to BuyRight. Your search, wishlist and wallet will appear here soon.
        </p>
        <LogoutButton />
      </section>
    </main>
  );
}