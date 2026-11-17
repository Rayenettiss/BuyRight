"use client";

import { useState, type ReactNode } from "react";
import { usePathname } from "next/navigation";
import { useQuery } from "@tanstack/react-query";

import { getFinancialSummary, getOnboardingProgress, getProfile } from "@/lib/api/onboarding";
import { AppHeader } from "./AppHeader";
import { AppSidebar } from "./AppSidebar";

/*
 * Same query keys as the onboarding wizard, so a save in the wizard
 * (which invalidates ["onboarding"]) refreshes the name, status and amount here.
 */
export const PROFILE_KEY = ["onboarding", "profile"];
export const SUMMARY_KEY = ["onboarding", "financial-summary"];
export const PROGRESS_KEY = ["onboarding-progress"];

/** Figma "Template page": sidebar on the left, header on top, page content below. */
export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  // The drawer (below md) closes on navigation: it remembers which page it was opened on.
  const [drawerOpenedOn, setDrawerOpenedOn] = useState<string | null>(null);
  const drawerOpen = drawerOpenedOn === pathname;

  const profile = useQuery({ queryKey: PROFILE_KEY, queryFn: getProfile });
  const progress = useQuery({ queryKey: PROGRESS_KEY, queryFn: getOnboardingProgress });
  const summary = useQuery({ queryKey: SUMMARY_KEY, queryFn: getFinancialSummary });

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
          progress={progress.data}
          summary={summary.data}
          summaryLoading={summary.isLoading || progress.isLoading}
        />
        <main className="flex flex-1 flex-col overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}
