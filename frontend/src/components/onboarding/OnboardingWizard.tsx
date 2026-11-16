
"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { FormAlert } from "@/components/auth/FormAlert";
import { ProfileStep } from "./steps/ProfileStep";
import { FinancesStep } from "./steps/FinancesStep";
import { BudgetStep } from "./steps/BudgetStep";
import { getOnboardingProgress } from "@/lib/api/onboarding";

const QUERY_KEY = ["onboarding-progress"];

const STEPS = [
  { key: "profile", label: "Profile" },
  { key: "incomes_expenses", label: "Incomes & expenses" },
  { key: "budget", label: "Budgeting" },
  { key: "shopping_preferences", label: "Shopping preferences" },
];

export function OnboardingWizard() {
  const router = useRouter();
  const queryClient = useQueryClient();

  const [selectedStep, setSelectedStep] = useState<number | null>(null);
  const [progressError, setProgressError] = useState("");

  const {
    data: progress,
    isLoading,
    isError,
    refetch,
  } = useQuery({
    queryKey: QUERY_KEY,
    queryFn: getOnboardingProgress,
  });

  useEffect(() => {
    if (progress?.is_complete) {
      router.replace("/");
    }
  }, [progress, router]);

  const nextIndex = progress
    ? STEPS.findIndex((step) => step.key === progress.next_step)
    : 0;

  const activeStep =
    selectedStep ?? (nextIndex >= 0 ? nextIndex : 0);

  function handleSkip() {
    setSelectedStep(Math.min(activeStep + 1, STEPS.length - 1));
  }

  async function handleComplete() {
    setProgressError("");

    try {
      await queryClient.invalidateQueries({ queryKey: QUERY_KEY });

      const result = await refetch();

      if (result.isError || !result.data) {
        throw new Error("Unable to refresh onboarding progress.");
      }

      if (result.data.is_complete) {
        router.replace("/");
        return;
      }

      setSelectedStep(Math.min(activeStep + 1, STEPS.length - 1));
    } catch {
      setProgressError(
        "Your information was saved, but progress could not be refreshed. Please try again.",
      );
      setSelectedStep(Math.min(activeStep + 1, STEPS.length - 1));
    }
  }

  if (isLoading || (!progress && !isError)) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-page p-6">
        <p className="text-body text-muted">Loading your onboarding...</p>
      </main>
    );
  }

  if (isError || !progress) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-page p-6">
        <section className="w-full max-w-md rounded-lg border border-line bg-surface p-8">
          <FormAlert message="Unable to load your onboarding progress." />
          <button
            type="button"
            onClick={() => void refetch()}
            className="mt-4 text-body font-semibold text-primary hover:underline"
          >
            Try again
          </button>
        </section>
      </main>
    );
  }

  const visualProgress = ((activeStep + 1) / STEPS.length) * 100;

  return (
    <main className="min-h-screen bg-page px-4 py-10 sm:px-6">
      <div className="mx-auto flex w-full max-w-3xl flex-col gap-8">
        <header className="flex flex-col gap-2 text-center">
          <p className="text-sm font-semibold uppercase tracking-wider text-primary">
            BuyRight
          </p>
          <h1 className="font-display text-heading-1 text-ink">
            Set up your account
          </h1>
          <p className="text-body text-muted">
            A few details will help us personalize your shopping experience.
          </p>
        </header>

        <section className="rounded-lg border border-line bg-surface p-5 shadow-card sm:p-8">
          <div className="mb-6 flex items-center justify-between gap-4">
            <p className="text-sm font-semibold text-ink">
              Step {activeStep + 1} of {STEPS.length}
            </p>
            <p className="text-sm text-muted">
              {progress.completed_steps} of {progress.total_steps} saved
            </p>
          </div>

          <div
            className="mb-8 h-2 overflow-hidden rounded-pill bg-card"
            role="progressbar"
            aria-label="Onboarding progress"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(visualProgress)}
          >
            <div
              className="h-full rounded-pill bg-primary transition-all"
              style={{ width: `${visualProgress}%` }}
            />
          </div>

          <nav
            aria-label="Onboarding steps"
            className="mb-8 grid grid-cols-4 gap-2"
          >
            {STEPS.map((step, index) => (
              <div
                key={step.key}
                className={`border-t-2 pt-2 text-xs sm:text-sm ${
                  index === activeStep
                    ? "border-primary font-semibold text-primary"
                    : progress.steps.find((item) => item.key === step.key)
                          ?.completed
                      ? "border-primary text-ink"
                      : "border-line text-muted"
                }`}
              >
                <span className="hidden sm:inline">{step.label}</span>
                <span className="sm:hidden">{index + 1}</span>
              </div>
            ))}
          </nav>

          {progressError ? (
            <div className="mb-6">
              <FormAlert message={progressError} />
            </div>
          ) : null}

          {activeStep === 0 ? (
            <ProfileStep
              onComplete={() => void handleComplete()}
              onSkip={handleSkip}
            />
          ) : null}

          {activeStep === 1 ? (
            <FinancesStep
              onComplete={() => void handleComplete()}
              onSkip={handleSkip}
            />
          ) : null}

          {activeStep === 2 ? (
            <BudgetStep
              onComplete={() => void handleComplete()}
              onSkip={handleSkip}
            />
          ) : null}

          {activeStep === 3 ? (
            <div className="flex flex-col gap-5">
              <div className="flex flex-col gap-2">
                <h2 className="font-display text-heading-2 text-ink">
                  Shopping preferences
                </h2>
                <p className="text-body text-muted">
                  Choose the categories you are interested in and the products
                  you would like to buy.
                </p>
              </div>

              <FormAlert message="This step is waiting for the shopping preferences API to be available. Your previous information has been saved." />

              <button
                type="button"
                onClick={() => setSelectedStep(2)}
                className="text-body font-semibold text-primary hover:underline"
              >
                Go back
              </button>
            </div>
          ) : null}

          {activeStep > 0 && activeStep < 3 ? (
            <button
              type="button"
              onClick={() => setSelectedStep(activeStep - 1)}
              className="mt-6 text-body text-muted transition-colors hover:text-ink"
            >
              Back to previous step
            </button>
          ) : null}
        </section>
      </div>
    </main>
  );
}
