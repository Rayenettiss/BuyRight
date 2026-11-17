"use client";

import React, { useEffect, useState } from "react";
import { AppSidebar } from "./AppSidebar";
import { AppHeader } from "./AppHeader";
import { getFinancialSummary, getProfile } from "@/lib/api/jobs";
import type { FinancialSummary, UserProfile } from "@/types/jobs";

interface AppShellProps {
  children: React.ReactNode;
}

export function AppShell({ children }: AppShellProps) {
  const [summary, setSummary] = useState<FinancialSummary | null>(null);
  const [profile, setProfile] = useState<UserProfile | null>(null);

  useEffect(() => {
    getFinancialSummary().then(setSummary);
    getProfile().then(setProfile);
  }, []);

  return (
    <div className="flex h-screen w-screen overflow-hidden bg-slate-50 font-body text-slate-900">
      <AppSidebar userProfile={profile} />
      <div className="flex flex-col flex-1 h-screen overflow-hidden">
        <AppHeader financialSummary={summary} />
        <main className="flex-1 flex overflow-hidden">{children}</main>
      </div>
    </div>
  );
}
