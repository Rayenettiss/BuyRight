"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { FormAlert } from "@/components/auth/FormAlert";
import { confirmOnboardingStep, getOnboardingProgress } from "@/lib/api/onboarding";
import { markOnboardingSeen } from "@/lib/onboarding/seen";
import type {
  OnboardingProgress,
  OnboardingStepKey,
  StepCompletion,
  StepProps,
} from "@/lib/onboarding/types";
import { Stepper } from "./Stepper";
import { BudgetStep } from "./steps/BudgetStep";
import { FinancesStep } from "./steps/FinancesStep";
import { PreferencesStep } from "./steps/PreferencesStep";
import { ProfileStep } from "./steps/ProfileStep";

export const PROGRESS_KEY = ["onboarding-progress"];

// The backend tracks 6 steps; the design shows 4 screens.
// A screen is done when every backend step it covers is completed.
const STEPS: {
  label: string;
  keys: OnboardingStepKey[];
  Component: (props: StepProps) => ReactNode;
  canSkip: boolean;
}[] = [
  { label: "Complete profile", keys: ["profile"], Component: ProfileStep, canSkip: false },
  {
    label: "Incomes & expenses",
    keys: ["income", "expenses", "instalments"],
    Component: FinancesStep,
    canSkip: true,
  },
  { label: "Budgeting", keys: ["budget"], Component: BudgetStep, canSkip: true },
  { label: "Shopping preferences", keys: ["preferences"], Component: PreferencesStep, canSkip: true },
];

const LAST_STEP = STEPS.length - 1;

function isStepDone(progress: OnboardingProgress, index: number): boolean {
  const done = new Set(progress.steps.filter((step) => step.completed).map((step) => step.key));
  return STEPS[index].keys.every((key) => done.has(key));
}

function firstIncompleteStep(progress: OnboardingProgress): number {
  const index = STEPS.findIndex((_, i) => !isStepDone(progress, i));
  return index >= 0 ? index : 0;
}

/** /onboarding?step=4 opens a given screen (used by "Edit my shops"). */
function stepFromUrl(): number | null {
  if (typeof window === "undefined") return null;
  const step = Number(new URLSearchParams(window.location.search).get("step"));
  return Number.isInteger(step) && step >= 1 && step <= STEPS.length ? step - 1 : null;
}

function confirmErrorMessage(error: unknown): string {
  const message = (error as { error?: { message?: unknown } } | null)?.error?.message;
  return typeof message === "string"
    ? `Your information was saved, but this step isn't complete yet: ${message}`
    : "Your information was saved, but we couldn't mark this step as complete. Please try again.";
}

export function OnboardingWizard() {
  const router = useRouter();
  const queryClient = useQueryClient();

  // Read once: a step asked for in the URL means the user came back to edit.
  const [requestedStep] = useState(stepFromUrl);
  const [selectedStep, setSelectedStep] = useState<number | null>(requestedStep);
  const [progressError, setProgressError] = useState("");
  const leaving = useRef(false);

  const { data: progress, isLoading, isError, refetch } = useQuery({
    queryKey: PROGRESS_KEY,
    queryFn: getOnboardingProgress,
  });

  // Someone who already finished everything has nothing to do here,
  // unless they came back on purpose to edit a step.
  useEffect(() => {
    if (progress?.is_complete && requestedStep === null && !leaving.current) {
      router.replace("/");
    }
  }, [progress, requestedStep, router]);

  const activeStep = selectedStep ?? (progress ? firstIncompleteStep(progress) : 0);

  function goTo(index: number) {
    setProgressError("");
    setSelectedStep(index);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function leaveTo(path: string) {
    leaving.current = true;
    markOnboardingSeen();
    router.push(path);
  }

  function handleSkip() {
    // Skipping the last screen: into the app, no scan, steps stay incomplete.
    if (activeStep === LAST_STEP) {
      leaveTo("/");
      return;
    }
    goTo(activeStep + 1);
  }

  async function handleComplete(completion?: StepCompletion) {
    setProgressError("");
    const absent = new Set(completion?.absent ?? []);
    let latest: OnboardingProgress | undefined;

    // Saving is not enough: the backend counts a step only once it is confirmed.
    try {
      for (const key of STEPS[activeStep].keys) {
        latest = await confirmOnboardingStep(key, absent.has(key));
      }
    } catch (error) {
      setProgressError(confirmErrorMessage(error));
      window.scrollTo({ top: 0, behavior: "smooth" });
      return; // stay on this step so the user can fix it
    }

    if (latest) queryClient.setQueryData(PROGRESS_KEY, latest);

    // "Continue" on the last screen starts the first scan, even when earlier
    // screens were skipped (they can be finished later from the home page).
    if (activeStep === LAST_STEP) {
      leaveTo("/scan");
      return;
    }

    goTo(activeStep + 1);
  }

  if (isLoading || (!progress && !isError)) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-page p-6">
        <p className="text-body text-muted">Loading your onboarding…</p>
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

  const { Component, canSkip } = STEPS[activeStep];

  return (
    <main className="min-h-screen bg-page px-3 py-4 sm:px-6 lg:flex lg:h-dvh lg:min-h-0 lg:flex-col lg:py-3">
      {/* Desktop: the card is exactly one screen tall, so the page never scrolls. */}
      <div className="mx-auto flex w-full max-w-7xl flex-col rounded-lg bg-card px-5 py-6 sm:px-10 lg:min-h-0 lg:flex-1 lg:px-14 lg:py-6">
        <Stepper
          labels={STEPS.map((step) => step.label)}
          activeIndex={activeStep}
          isDone={(index) => isStepDone(progress, index)}
        />

        <p className="sr-only" aria-live="polite">
          Step {activeStep + 1} of {STEPS.length}: {STEPS[activeStep].label}
        </p>

        <div className="mt-6 flex flex-col lg:min-h-0 lg:flex-1">
          {progressError ? (
            <div className="mb-4 shrink-0">
              <FormAlert message={progressError} />
            </div>
          ) : null}

          {/* lg:*:h-full lets the step's <form> fill the space left under the stepper. */}
          <div className="lg:min-h-0 lg:flex-1 lg:*:h-full">
            <Component
              key={activeStep}
              onComplete={(completion) => void handleComplete(completion)}
              onBack={activeStep > 0 ? () => goTo(activeStep - 1) : undefined}
              onSkip={canSkip ? handleSkip : undefined}
            />
          </div>
        </div>
      </div>
    </main>
  );
}