"use client";

import { useSyncExternalStore } from "react";

/*
 * Remembers, in this browser, that the user has been through the whole wizard
 * (finished it or skipped the last step). From then on the home page lets them
 * in and shows a "Finish your setup" banner instead of forcing /onboarding.
 */
const KEY = "buyright:onboarding-seen";

export function markOnboardingSeen(): void {
  try {
    window.localStorage.setItem(KEY, "1");
  } catch {
    // Storage blocked (private mode, policy): the user will see the wizard again.
  }
}

export function hasSeenOnboarding(): boolean {
  try {
    return window.localStorage.getItem(KEY) === "1";
  } catch {
    return false;
  }
}

const subscribe = () => () => {};

/** false on the server and during hydration, then the stored value. */
export function useOnboardingSeen(): boolean {
  return useSyncExternalStore(subscribe, hasSeenOnboarding, () => false);
}