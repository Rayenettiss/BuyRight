"use client";

import { useSearchParams } from "next/navigation";
import { FormAlert } from "./FormAlert";

/** Shown on /login when the backend redirected back with ?error=google_failed. */
export function GoogleErrorAlert() {
  const params = useSearchParams();
  if (params.get("error") !== "google_failed") return null;
  return <FormAlert message="Google sign-in failed. Please try again." />;
}
