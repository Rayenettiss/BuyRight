import type { OnboardingProgress, OnboardingStepKey } from "./types";

/**
 * The 4 setup screens of the Figma wizard and the backend steps each one covers.
 * A screen is done when every backend step it covers is completed.
 * (Same mapping as OnboardingWizard; both move to the 4-section model of the
 * setup plan once GET /me/onboarding exists.)
 */
export const SETUP_SCREENS: { label: string; step: number; keys: OnboardingStepKey[] }[] = [
  { label: "Your profile", step: 1, keys: ["profile"] },
  { label: "Incomes & expenses", step: 2, keys: ["income", "expenses", "instalments"] },
  { label: "Budget", step: 3, keys: ["budget"] },
  { label: "Shopping preferences", step: 4, keys: ["preferences"] },
];

function doneKeys(progress: OnboardingProgress): Set<OnboardingStepKey> {
  return new Set(progress.steps.filter((step) => step.completed).map((step) => step.key));
}

export function isScreenDone(progress: OnboardingProgress, keys: OnboardingStepKey[]): boolean {
  const done = doneKeys(progress);
  return keys.every((key) => done.has(key));
}

/** True when the budget screen is done, so verdicts and "Available to spend" mean something. */
export function hasBudget(progress: OnboardingProgress | undefined): boolean {
  return progress !== undefined && isScreenDone(progress, ["budget"]);
}
