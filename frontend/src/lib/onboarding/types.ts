import type { components } from "@/types/api";

export type SetupState = components["schemas"]["SetupState"];
export type SetupSection = components["schemas"]["SetupSection"];
export type SectionStatus = components["schemas"]["SectionStatus"];

/** Props every onboarding step receives from the wizard. */
export interface StepProps {
  /** The step saved its data: the wizard moves on. */
  onComplete: () => void;
  /** Missing on the first step (Figma: no Back there). */
  onBack?: () => void;
  /** Missing where the design has no "Skip for now". */
  onSkip?: () => void;
  /** Settings page: the same form, with Save changes / Discard changes instead of the wizard buttons. */
  editing?: boolean;
}
