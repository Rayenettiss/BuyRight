"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { FormAlert } from "@/components/auth/FormAlert";
import { finishSetup, getSetup, skipSection } from "@/lib/api/onboarding";
import { listJobs } from "@/lib/api/jobs";
import { SETUP_KEY } from "@/lib/onboarding/keys";
import { redirectTo } from "@/lib/navigation";
import { SETUP_SCREENS, isSectionDone, stepOf } from "@/lib/onboarding/screens";
import type { SetupSection, SetupState, StepProps } from "@/lib/onboarding/types";
import { Stepper } from "./Stepper";
import { BudgetStep } from "./steps/BudgetStep";
import { FinancesStep } from "./steps/FinancesStep";
import { PreferencesStep } from "./steps/PreferencesStep";
import { ProfileStep } from "./steps/ProfileStep";

const COMPONENTS: Record<SetupSection, (props: StepProps) => ReactNode> = {
  profile: ProfileStep,
  money: FinancesStep,
  budget: BudgetStep,
  shopping: PreferencesStep,
};

const LAST_STEP = SETUP_SCREENS.length - 1;

/** /onboarding?step=2 opens a given screen ("Finish setup", "Set your budget", edits). */
function parseStep(value: string | null): number | null {
  const step = Number(value);
  return value !== null && Number.isInteger(step) && step >= 1 && step <= SETUP_SCREENS.length
    ? step - 1
    : null;
}

function errorMessage(error: unknown, fallback: string): string {
  const message = (error as { error?: { message?: unknown } } | null)?.error?.message;
  return typeof message === "string" ? message : fallback;
}

/**
 * The 4-screen setup wizard. The server decides what is complete (from the saved
 * data); the wizard only saves screens, records "Skip for now", and records
 * leaving the last screen ("finish").
 *
 * - Step 1 (profile) is required: until it is saved, the other screens stay closed.
 * - Continue on the last screen: finish, then the first scan if the setup allows it
 *   (profile + shops + categories) and none was started yet; otherwise home.
 * - Skip on the last screen: finish, then home (the home page shows "Finish setup").
 * - Someone who already finished lands on home, unless they opened a given step.
 */
export function OnboardingWizard() {
  const router = useRouter();
  const queryClient = useQueryClient();

  // Read from the router, not window.location: during a client navigation the
  // wizard renders before the browser URL changes.
  const searchParams = useSearchParams();
  const [requestedStep] = useState(() => parseStep(searchParams.get("step")));
  const [selectedStep, setSelectedStep] = useState<number | null>(requestedStep);
  const [actionError, setActionError] = useState("");
  const [busy, setBusy] = useState(false);
  // Set once the user leaves the last screen, so the "already finished" redirect
  // below does not override the way out (/scan or home).
  const [leaving, setLeaving] = useState(false);

  const { data: setup, isPending, isError, refetch } = useQuery({
    queryKey: SETUP_KEY,
    queryFn: getSetup,
  });

  const finished = Boolean(setup?.finished_at);
  // Already through the wizard and no screen asked for: home.
  const sendHome = finished && requestedStep === null && !leaving;
  useEffect(() => {
    if (sendHome) redirectTo("/");
  }, [sendHome]);

  const profileDone = setup ? isSectionDone(setup, "profile") : false;
  const firstToDo = setup?.next_section ? stepOf(setup.next_section) - 1 : 0;
  // Nothing past step 1 until the profile is saved.
  const activeStep = profileDone ? (selectedStep ?? firstToDo) : 0;

  function goTo(index: number) {
    setActionError("");
    setSelectedStep(index);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  /** Fresh state from the server after a save (the step already invalidated it). */
  async function latestSetup(): Promise<SetupState | undefined> {
    const result = await refetch();
    return result.data;
  }

  async function leave(afterContinue: boolean) {
    setBusy(true);
    setActionError("");
    try {
      setLeaving(true);
      const state = await finishSetup();
      queryClient.setQueryData(SETUP_KEY, state);

      let target = "/";
      if (afterContinue && state.readiness.can_scan) {
        // The scan screen starts the first scan; a second one is never started from here.
        const jobs = await listJobs().catch(() => []);
        if (jobs.length === 0) target = "/scan";
      }
      router.push(target);
    } catch (error) {
      setLeaving(false);
      setActionError(errorMessage(error, "We couldn't finish your setup. Please try again."));
      window.scrollTo({ top: 0, behavior: "smooth" });
    } finally {
      setBusy(false);
    }
  }

  async function handleComplete() {
    const state = await latestSetup();
    const section = SETUP_SCREENS[activeStep].section;
    if (state && section === "profile" && !isSectionDone(state, "profile")) {
      setActionError("Your profile is missing something: check the name, city and status.");
      return;
    }
    if (activeStep === LAST_STEP) {
      await leave(true);
      return;
    }
    goTo(activeStep + 1);
  }

  async function handleSkip() {
    const section = SETUP_SCREENS[activeStep].section;
    setBusy(true);
    setActionError("");
    try {
      const state = await skipSection(section);
      queryClient.setQueryData(SETUP_KEY, state);
    } catch (error) {
      setActionError(errorMessage(error, "We couldn't skip this step. Please try again."));
      return;
    } finally {
      setBusy(false);
    }
    if (activeStep === LAST_STEP) {
      await leave(false);
      return;
    }
    goTo(activeStep + 1);
  }

  if (isPending || sendHome) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-page p-6">
        <p className="text-body text-muted">Loading your setup…</p>
      </main>
    );
  }

  if (isError) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-page p-6">
        <section className="w-full max-w-md rounded-lg border border-line bg-surface p-8">
          <FormAlert message="Unable to load your setup." />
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

  const screen = SETUP_SCREENS[activeStep];
  const Component = COMPONENTS[screen.section];
  const skippable = setup.sections.find((item) => item.key === screen.section)?.skippable ?? false;

  return (
    <main className="min-h-screen bg-page px-3 py-4 sm:px-6 lg:flex lg:h-dvh lg:min-h-0 lg:flex-col lg:py-3">
      {/* Desktop: the card is exactly one screen tall, so the page never scrolls. */}
      <div className="mx-auto flex w-full max-w-7xl flex-col rounded-lg bg-card px-5 py-6 sm:px-10 lg:min-h-0 lg:flex-1 lg:px-14 lg:py-6">
        {finished ? (
          <Link href="/" className="mb-3 self-start text-small font-semibold text-primary hover:underline">
            ← Back to home
          </Link>
        ) : null}

        <Stepper
          labels={SETUP_SCREENS.map((item) => item.label)}
          activeIndex={activeStep}
          isDone={(index) => isSectionDone(setup, SETUP_SCREENS[index].section)}
          // Screens open once the profile is saved; the profile is always open.
          onSelect={profileDone ? goTo : undefined}
        />

        <p className="sr-only" aria-live="polite">
          Step {activeStep + 1} of {SETUP_SCREENS.length}: {screen.label}
        </p>

        <div className="mt-6 flex flex-col lg:min-h-0 lg:flex-1">
          {actionError ? (
            <div className="mb-4 shrink-0">
              <FormAlert message={actionError} />
            </div>
          ) : null}

          {/* lg:*:h-full lets the step's <form> fill the space left under the stepper. */}
          <div className={`lg:min-h-0 lg:flex-1 lg:*:h-full ${busy ? "pointer-events-none opacity-60" : ""}`}>
            <Component
              key={activeStep}
              onComplete={() => void handleComplete()}
              onBack={activeStep > 0 ? () => goTo(activeStep - 1) : undefined}
              onSkip={skippable ? () => void handleSkip() : undefined}
            />
          </div>
        </div>
      </div>
    </main>
  );
}
