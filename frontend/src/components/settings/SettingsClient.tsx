"use client";

import { useState, type KeyboardEvent } from "react";
import { useRouter, useSearchParams } from "next/navigation";

import { PageContainer, PageHeader } from "@/components/app/PageContainer";
import { BudgetStep } from "@/components/onboarding/steps/BudgetStep";
import { FinancesStep } from "@/components/onboarding/steps/FinancesStep";
import { PreferencesStep } from "@/components/onboarding/steps/PreferencesStep";
import { DeleteAccountSection } from "./DeleteAccountSection";
import { NotificationSettingsForm } from "./NotificationSettingsForm";

type Section = "finances" | "budget" | "preferences" | "notifications" | "account";

const SECTIONS: { key: Section; label: string; href: string }[] = [
  { key: "finances", label: "Incomes & expenses", href: "/settings" },
  { key: "budget", label: "Budget & limit", href: "/settings?tab=budget" },
  { key: "preferences", label: "Shopping preferences", href: "/settings?tab=preferences" },
  { key: "notifications", label: "Notifications", href: "/settings?tab=notifications" },
  { key: "account", label: "Account", href: "/settings?tab=account" },
];

function sectionFromTab(tab: string | null): Section {
  if (tab === "budget") return "budget";
  if (tab === "preferences") return "preferences";
  if (tab === "notifications") return "notifications";
  if (tab === "account") return "account";
  return "finances";
}

/** What the page says after Save changes on the shopping tab, by the scan the save started. */
function preferencesSavedMessage(rescan: string | undefined): string {
  if (rescan === "started") return "Saved. We started a new scan of your shops with these choices.";
  if (rescan === "already_running") return "Saved. A scan is already running; the next one uses these choices.";
  return "Saved. Your results now follow these choices.";
}

/**
 * Settings: the setup forms for incomes, expenses, instalments, budget, monthly
 * limit and shopping preferences, with Save changes / Discard changes. Saving
 * refreshes the header amount, every verdict and the advice (rule 5); a change
 * of shops, categories or wanted products also starts a new scan.
 */
export function SettingsClient() {
  const router = useRouter();
  const params = useSearchParams();
  const section = sectionFromTab(params.get("tab"));
  const [saved, setSaved] = useState<{ section: Section; message: string } | null>(null);

  function select(item: (typeof SECTIONS)[number], focus = false) {
    router.replace(item.href, { scroll: false });
    setSaved(null);
    if (focus) document.getElementById(`settings-tab-${item.key}`)?.focus();
  }

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const last = SECTIONS.length - 1;
    const target =
      event.key === "ArrowRight"
        ? index === last ? 0 : index + 1
        : event.key === "ArrowLeft"
          ? index === 0 ? last : index - 1
          : event.key === "Home"
            ? 0
            : event.key === "End"
              ? last
              : null;
    if (target === null) return;
    event.preventDefault();
    select(SECTIONS[target], true);
  }

  return (
    <PageContainer>
      <PageHeader
        title="Settings"
        description="Your money and notifications"
      />

      <div role="tablist" aria-label="Settings" className="flex flex-wrap gap-2 border-b border-line">
        {SECTIONS.map((item, index) => {
          const active = section === item.key;
          return (
            <button
              key={item.key}
              id={`settings-tab-${item.key}`}
              type="button"
              role="tab"
              aria-selected={active}
              aria-controls="settings-panel"
              tabIndex={active ? 0 : -1}
              onClick={() => select(item)}
              onKeyDown={(event) => onKeyDown(event, index)}
              className={`-mb-px border-b-2 px-4 py-3 text-body font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus ${
                active ? "border-primary text-primary" : "border-transparent text-muted hover:text-ink"
              }`}
            >
              {item.label}
            </button>
          );
        })}
      </div>

      {saved?.section === section ? (
        <p role="status" className="rounded-md bg-signal-fits-tint px-4 py-3 text-small font-semibold text-signal-fits">
          {saved.message}
        </p>
      ) : null}

      <section
        id="settings-panel"
        role="tabpanel"
        aria-labelledby={`settings-tab-${section}`}
        tabIndex={0}
        className="rounded-lg border border-line bg-surface p-5 shadow-card focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus sm:p-8"
      >
        {section === "finances" ? (
          <FinancesStep
            editing
            onComplete={() => setSaved({ section, message: "Saved. Your verdicts and advice now use these figures." })}
          />
        ) : section === "budget" ? (
          <BudgetStep
            editing
            onComplete={() => setSaved({ section, message: "Saved. Your verdicts and advice now use these figures." })}
          />
        ) : section === "notifications" ? (
          <NotificationSettingsForm onSaved={() => setSaved({ section, message: "Saved. Your notification choices are updated." })} />
        ) : section === "account" ? (
          <DeleteAccountSection />
        ) : (
          <PreferencesStep
            editing
            onComplete={(info) => setSaved({ section, message: preferencesSavedMessage(info?.rescan) })}
          />
        )}
      </section>
    </PageContainer>
  );
}
