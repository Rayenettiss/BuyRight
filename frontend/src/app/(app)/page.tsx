
"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";

import { LogoutButton } from "@/components/app/LogoutButton";
import { getOnboardingProgress } from "@/lib/api/onboarding";

export default function HomePage() {
  const router = useRouter();

  const {
    data: progress,
    isLoading,
    isError,
    refetch,
  } = useQuery({
    queryKey: ["onboarding-progress"],
    queryFn: getOnboardingProgress,
  });

  useEffect(() => {
    if (progress && !progress.is_complete) {
      router.replace("/onboarding");
    }
  }, [progress, router]);

  if (isLoading || (progress && !progress.is_complete)) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-page p-6">
        <p className="text-body text-muted">Loading your account...</p>
      </main>
    );
  }

  if (isError || !progress) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-page p-6">
        <section className="flex w-full max-w-md flex-col gap-4 rounded-lg border border-line bg-surface p-8">
          <h1 className="font-display text-heading-2 text-ink">
            Unable to load your account
          </h1>
          <p className="text-body text-muted">
            We could not retrieve your onboarding progress.
          </p>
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
    <main className="flex min-h-screen flex-1 items-center justify-center bg-page p-6">
      <section className="flex w-full max-w-md flex-col gap-6 rounded-lg border border-line bg-surface p-8">
        <h1 className="font-display text-heading-2 text-ink">
          You are signed in
        </h1>
        <p className="text-body text-muted">
          Welcome to BuyRight. Your search, wishlist and wallet will appear here soon.
        </p>
        <LogoutButton />
      </section>
    </main>
  );
}
