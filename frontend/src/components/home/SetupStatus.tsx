"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";

import { PageContainer } from "@/components/app/PageContainer";
import { ArrowRightIcon, CheckCircleIcon, CheckIcon } from "@/components/ui/icons";
import { getSetup } from "@/lib/api/onboarding";
import { SETUP_KEY } from "@/lib/onboarding/keys";
import { SETUP_SCREENS, stepOf } from "@/lib/onboarding/screens";
import type { SectionStatus } from "@/lib/onboarding/types";

const CARD = "w-full max-w-xl rounded-lg border border-line bg-surface p-6 shadow-card md:p-8";
const ACTION =
  "inline-flex h-12 items-center justify-center gap-2 rounded-md bg-primary px-6 text-body font-semibold text-on-primary transition-colors hover:bg-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";

const STATUS_TEXT: Record<SectionStatus, string> = {
  complete: "Done",
  skipped: "Skipped",
  incomplete: "Not finished",
  not_started: "To do",
};

/**
 * Home while Discover is not built: a call to finish the setup, or "Setup done".
 * Nothing else is shown. (The layout already sent users who never went through
 * the wizard there, so this only shows to people who have.)
 */
export function SetupStatus() {
  const { data: setup, isPending, isError, refetch } = useQuery({
    queryKey: SETUP_KEY,
    queryFn: getSetup,
  });

  let content;
  if (isPending) {
    content = <div aria-hidden="true" className={`${CARD} h-80 animate-pulse`} />;
  } else if (isError) {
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
  } else if (setup.is_complete) {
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
    const statusOf = (section: string) =>
      setup.sections.find((item) => item.key === section)?.status ?? "not_started";
    const next = setup.next_section ?? "profile";

    content = (
      <section className={CARD} aria-labelledby="finish-setup">
        <p className="text-small font-semibold uppercase tracking-wide text-muted">
          {setup.completed} of {setup.total} done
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
          aria-valuemax={setup.total}
          aria-valuenow={setup.completed}
        >
          <div className="h-full rounded-pill bg-primary" style={{ width: `${setup.percentage}%` }} />
        </div>

        <ol className="mt-6 flex flex-col gap-1">
          {SETUP_SCREENS.map((screen) => {
            const status = statusOf(screen.section);
            const done = status === "complete";
            return (
              <li key={screen.section}>
                <Link
                  href={`/onboarding?step=${screen.step}`}
                  className="flex items-center gap-3 rounded-md px-2 py-2 transition-colors hover:bg-page"
                >
                  <span
                    className={`flex size-7 shrink-0 items-center justify-center rounded-pill text-small font-semibold ${
                      done ? "bg-primary text-on-primary" : "border border-line text-muted"
                    }`}
                  >
                    {done ? <CheckIcon className="size-4" /> : screen.step}
                  </span>
                  <span className={`flex-1 text-body ${done ? "text-muted" : "text-ink"}`}>{screen.label}</span>
                  <span className="text-small text-muted">{STATUS_TEXT[status]}</span>
                </Link>
              </li>
            );
          })}
        </ol>

        <Link href={`/onboarding?step=${stepOf(next)}`} className={`${ACTION} mt-8 w-full sm:w-auto`}>
          Finish setup
          <ArrowRightIcon className="size-5" />
        </Link>
      </section>
    );
  }

  return <PageContainer>{content}</PageContainer>;
}
