"use client";

import { useEffect, useState, type ReactNode } from "react";
import { usePathname } from "next/navigation";
import { useQuery } from "@tanstack/react-query";

import { getFinancialSummary, getProfile, getSetup } from "@/lib/api/onboarding";
import { PROFILE_KEY, SETUP_KEY, SUMMARY_KEY } from "@/lib/onboarding/keys";
import { stepOf } from "@/lib/onboarding/screens";
import { isUnreachable } from "@/lib/api/retry";
import { redirectTo } from "@/lib/navigation";
import { AppHeader } from "./AppHeader";
import { AppSidebar } from "./AppSidebar";
import { BudgetBanner } from "./BudgetBanner";
import { ConnectionProblem } from "./ConnectionProblem";
import { SessionSkeleton } from "./SessionSkeleton";

/**
 * Figma "Template page": sidebar on the left, header on top, page content below.
 * Someone who has not been through the setup wizard yet is sent there first.
 */
export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  // The drawer (below md) closes on navigation: it remembers which page it was opened on.
  const [drawerOpenedOn, setDrawerOpenedOn] = useState<string | null>(null);
  const drawerOpen = drawerOpenedOn === pathname;

  const setup = useQuery({ queryKey: SETUP_KEY, queryFn: getSetup });
  const profile = useQuery({ queryKey: PROFILE_KEY, queryFn: getProfile });
  const hasVerdicts = setup.data?.readiness.has_verdicts ?? false;
  const summary = useQuery({
    queryKey: SUMMARY_KEY,
    queryFn: getFinancialSummary,
    enabled: hasVerdicts,
  });

  const mustOnboard = setup.data !== undefined && setup.data.finished_at === null;
  useEffect(() => {
    if (mustOnboard) redirectTo("/onboarding");
  }, [mustOnboard]);

  // Server unreachable (API starting or restarting): say so while the query keeps
  // retrying, instead of an endless skeleton; the page comes back on its own.
  if (setup.isPending && setup.failureCount > 0 && isUnreachable(setup.failureReason)) {
    return <ConnectionProblem error={setup.failureReason} retrying onRetry={() => void setup.refetch()} />;
  }
  if (setup.isPending || mustOnboard) return <SessionSkeleton />;

  // The first of the money or budget screens still to do (rule 20), else the wallet.
  const budgetHref = hasVerdicts
    ? "/wallet"
    : `/onboarding?step=${stepOf(setup.data?.readiness.missing_for_verdicts[0] ?? "budget")}`;

  if (setup.isError) {
    return <ConnectionProblem error={setup.error} retrying={false} onRetry={() => void setup.refetch()} />;
  }

  return (
    <div className="flex h-dvh overflow-hidden bg-page font-body text-ink">
      <AppSidebar
        profile={profile.data ?? null}
        open={drawerOpen}
        onClose={() => setDrawerOpenedOn(null)}
      />
      <div className="flex min-w-0 flex-1 flex-col">
        <AppHeader
          onOpenMenu={() => setDrawerOpenedOn(pathname)}
          hasVerdicts={hasVerdicts}
          summary={summary.data ?? undefined}
          loading={hasVerdicts && summary.isPending}
          budgetHref={budgetHref}
        />
        {/* relative: the only scroll box of the page also contains anything
            positioned inside it (sr-only labels, overlays), so nothing can make
            the document taller and add a second scrollbar. */}
        <main className="relative flex min-w-0 flex-1 flex-col overflow-y-auto">
          <BudgetBanner
            hasVerdicts={hasVerdicts}
            available={summary.data?.available}
            negative={summary.data?.negative_available_warning ?? false}
            budgetHref={budgetHref}
          />
          {children}
        </main>
      </div>
    </div>
  );
}
