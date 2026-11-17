import type { SetupSection, SetupState } from "./types";

/** The 4 wizard screens, one per setup section, in order. */
export const SETUP_SCREENS: { section: SetupSection; label: string; step: number }[] = [
  { section: "profile", label: "Your profile", step: 1 },
  { section: "money", label: "Incomes & expenses", step: 2 },
  { section: "budget", label: "Budget", step: 3 },
  { section: "shopping", label: "Shopping preferences", step: 4 },
];

export function isSectionDone(state: SetupState, section: SetupSection): boolean {
  return state.sections.some((item) => item.key === section && item.status === "complete");
}

/** 1-based wizard step of a section. */
export function stepOf(section: SetupSection): number {
  return SETUP_SCREENS.find((screen) => screen.section === section)?.step ?? 1;
}
