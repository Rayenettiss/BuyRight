"use client";

import { useSearchParams } from "next/navigation";
import { FormAlert } from "./FormAlert";

/** Shown on /login: ?error=google_failed (Google redirect) or ?deleted=1 (account deleted). */
export function GoogleErrorAlert() {
  const params = useSearchParams();
  if (params.get("error") === "google_failed") {
    return <FormAlert message="Google sign-in failed. Please try again." />;
  }
  // After Settings > Account > Delete my account.
  if (params.get("deleted") === "1") {
    return (
      <p role="status" className="text-auth-body font-medium text-ink">
        Your account has been deleted.
      </p>
    );
  }
  return null;
}
