import type { components } from "@/types/api";

export type OnboardingStepKey = components["schemas"]["OnboardingStepKey"];
export type OnboardingProgress = components["schemas"]["OnboardingProgressResponse"];

/** What a step tells the wizard after it has saved successfully. */
export interface StepCompletion {
  /** Backend steps the user has nothing for (only "expenses" / "instalments"). */
  absent?: OnboardingStepKey[];
}

/** Props every onboarding step receives from the wizard. */
export interface StepProps {
  onComplete: (completion?: StepCompletion) => void;
  /** Missing on the first step (Figma: no Back there). */
  onBack?: () => void;
  /** Missing where the design has no "Skip for now". */
  onSkip?: () => void;
}