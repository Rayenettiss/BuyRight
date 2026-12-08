"use client";

import { useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";

import { PageContainer, PageHeader } from "@/components/app/PageContainer";
import { BudgetStep } from "@/components/onboarding/steps/BudgetStep";
import { FinancesStep } from "@/components/onboarding/steps/FinancesStep";

type Section = "finances" | "budget";

const SECTIONS: { key: Section; label: string }[] = [
  { key: "finances", label: "Incomes & expenses" },
  { key: "budget", label: "Budget & limit" },
];

/**
 * Settings → Your money: the setup forms for incomes, expenses, instalments,
 * budget and monthly limit, with Save changes / Discard changes. Saving
 * refreshes the header amount, every verdict and the advice (rule 5).
 */
export function SettingsClient() {
  const router = useRouter();
  const params = useSearchParams();
  const section: Section = params.get("tab") === "budget" ? "budget" : "finances";
  const [saved, setSaved] = useState<Section | null>(null);

  return (
    <PageContainer>
      <PageHeader
        title="Settings"
        description="Your money: change your incomes, expenses, budget or monthly limit at any time. Verdicts and advice update as soon as you save."
      />

      <div role="tablist" aria-label="Your money" className="flex flex-wrap gap-2 border-b border-line">
        {SECTIONS.map((item) => {
          const active = section === item.key;
          return (
            <button
              key={item.key}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => {
                router.replace(item.key === "budget" ? "/settings?tab=budget" : "/settings", { scroll: false });
                setSaved(null);
              }}
              className={`-mb-px border-b-2 px-4 py-3 text-body font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus ${
                active ? "border-primary text-primary" : "border-transparent text-muted hover:text-ink"
              }`}
            >
              {item.label}
            </button>
          );
        })}
      </div>

      {saved === section ? (
        <p role="status" className="rounded-md bg-signal-fits-tint px-4 py-3 text-small font-semibold text-signal-fits">
          Saved. Your verdicts and advice now use these figures.
        </p>
      ) : null}

      <section role="tabpanel" className="rounded-lg border border-line bg-surface p-5 shadow-card sm:p-8">
        {section === "finances" ? (
          <FinancesStep editing onComplete={() => setSaved("finances")} />
        ) : (
          <BudgetStep editing onComplete={() => setSaved("budget")} />
        )}
      </section>
    </PageContainer>
  );
}
