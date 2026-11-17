"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";

import { PROGRESS_KEY } from "@/components/app/AppShell";
import { ArrowRightIcon, CheckCircleIcon, CheckIcon } from "@/components/ui/icons";
import { getOnboardingProgress } from "@/lib/api/onboarding";
import { SETUP_SCREENS, isScreenDone } from "@/lib/onboarding/screens";

const CARD = "w-full max-w-xl rounded-lg border border-line bg-surface p-6 shadow-card md:p-8";
const ACTION =
  "inline-flex h-12 items-center justify-center gap-2 rounded-md bg-primary px-6 text-body font-semibold text-on-primary transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";

/**
 * Home while Discover is not built: a call to finish the setup, or "Setup done".
 * Nothing else is shown until the setup is complete.
 */
export function SetupStatus() {
  const { data: progress, isLoading, isError, refetch } = useQuery({
    queryKey: PROGRESS_KEY,
    queryFn: getOnboardingProgress,
  });

  let content;
  if (isLoading) {
    content = <div aria-hidden="true" className={`${CARD} h-80 animate-pulse`} />;
  } else if (isError || !progress) {
    content = (
      <section className={CARD}>
        <h1 className="font-display text-heading-3 text-ink">We couldn&apos;t load your setup</h1>
        <p className="mt-2 text-body text-muted">Check your connection and try again.</p>
        <button
          type="button"
          onClick={() => void refetch()}
          className="mt-6 text-body font-semibold text-primary hover:underline"
        >
          Try again
        </button>
      </section>
    );
  } else if (progress.is_complete) {
    content = (
      <section className={`${CARD} flex flex-col items-center gap-4 text-center`} aria-labelledby="setup-done">
        <CheckCircleIcon className="size-14 text-primary" />
        <h1 id="setup-done" className="font-display text-heading-2 text-ink">
          Setup done
        </h1>
        <p className="text-body text-muted">Your profile, money and shopping preferences are all set.</p>
      </section>
    );
  } else {
    const screens = SETUP_SCREENS.map((screen) => ({
      ...screen,
      done: isScreenDone(progress, screen.keys),
    }));
    const doneCount = screens.filter((screen) => screen.done).length;

    content = (
      <section className={CARD} aria-labelledby="finish-setup">
        <p className="text-small font-semibold uppercase tracking-wide text-muted">
          {doneCount} of {screens.length} done
        </p>
        <h1 id="finish-setup" className="mt-2 font-display text-heading-2 text-ink">
          Finish your setup
        </h1>
        <p className="mt-2 text-body text-muted">
          BuyRight needs your money and shopping preferences before it can tell you what you can
          afford.
        </p>

        <div
          className="mt-6 h-2 overflow-hidden rounded-pill bg-selected"
          role="progressbar"
          aria-label="Setup progress"
          aria-valuemin={0}
          aria-valuemax={screens.length}
          aria-valuenow={doneCount}
        >
          <div className="h-full rounded-pill bg-primary" style={{ width: `${(doneCount / screens.length) * 100}%` }} />
        </div>

        <ol className="mt-6 flex flex-col gap-3">
          {screens.map((screen) => (
            <li key={screen.step} className="flex items-center gap-3">
              <span
                className={`flex size-7 shrink-0 items-center justify-center rounded-pill text-small font-semibold ${
                  screen.done ? "bg-primary text-on-primary" : "border border-line text-muted"
                }`}
              >
                {screen.done ? <CheckIcon className="size-4" /> : screen.step}
              </span>
              <span className={`text-body ${screen.done ? "text-muted" : "text-ink"}`}>{screen.label}</span>
              <span className="sr-only">{screen.done ? "(done)" : "(to do)"}</span>
            </li>
          ))}
        </ol>

        <Link href="/onboarding" className={`${ACTION} mt-8 w-full sm:w-auto`}>
          Finish setup
          <ArrowRightIcon className="size-5" />
        </Link>
      </section>
    );
  }

  return <div className="flex flex-1 items-start justify-center px-4 py-8 md:px-12 md:py-16">{content}</div>;
}
