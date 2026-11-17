"use client";

import { useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";

import { LogoutButton } from "@/components/app/LogoutButton";
import { getOnboardingProgress } from "@/lib/api/onboarding";
import { useOnboardingSeen } from "@/lib/onboarding/seen";
import { AppShell } from "@/components/app/AppShell";
import { ScanScreen } from "@/components/scan/ScanScreen";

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
    <AppShell>
      <div className="flex-1 flex flex-col overflow-y-auto">
        {!progress.is_complete ? (
          <div className="px-6 pt-4">
            <div
              role="status"
              className="flex w-full flex-col gap-3 rounded-xl border border-amber-300 bg-amber-50 p-4 sm:flex-row sm:items-center sm:justify-between text-xs"
            >
              <div>
                <p className="font-semibold text-amber-900">Finish your setup</p>
                <p className="text-amber-800 text-[11px] mt-0.5">
                  {progress.completed_steps} of {progress.total_steps} parts done. Your results get better
                  once your profile is complete.
                </p>
              </div>
              <Link
                href="/onboarding"
                className="inline-flex h-8 shrink-0 items-center justify-center rounded-lg bg-[#0b1849] px-4 font-semibold text-white hover:bg-slate-800"
              >
                Continue setup
              </Link>
            </div>
          </div>
        ) : null}
        <ScanScreen />
      </div>
    </AppShell>
  );
}
