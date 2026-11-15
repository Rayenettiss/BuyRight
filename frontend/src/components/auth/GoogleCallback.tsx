"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { LockIcon } from "@/components/ui/icons";
import { setTokens } from "@/lib/auth/storage";
import { ResetCard, ReturnLink } from "./ResetCard";

/**
 * Landing page of the Google flow. The backend redirects here with the tokens in
 * the URL fragment (#access_token=...&refresh_token=...&token_type=bearer).
 * The fragment is cleared immediately, the tokens are stored as a persistent
 * session (same as "Remember me") and the user is sent to the app. The session
 * is then validated by the app on its first authenticated request (there is no
 * "current user" endpoint in the API yet; a 401 triggers the refresh flow).
 */
export function GoogleCallback() {
  const router = useRouter();
  const [failed, setFailed] = useState(false);
  const handled = useRef(false);

  useEffect(() => {
    // Strict Mode runs effects twice in development; the hash is read only once.
    if (handled.current) return;
    handled.current = true;

    const params = new URLSearchParams(window.location.hash.replace(/^#/, ""));
    window.history.replaceState(null, "", window.location.pathname + window.location.search);

    const accessToken = params.get("access_token");
    const refreshToken = params.get("refresh_token");
    if (!accessToken || !refreshToken) {
      // Deferred so the state update is not synchronous inside the effect body.
      queueMicrotask(() => setFailed(true));
      return;
    }
    setTokens({ accessToken, refreshToken }, true);
    router.replace("/");
  }, [router]);

  if (failed) {
    return (
      <ResetCard
        icon={<LockIcon className="size-10" />}
        title="Sign-in failed"
        description="Google sign-in failed. Please try again."
        hideReturnLink
      >
        <ReturnLink label="Back to login" />
      </ResetCard>
    );
  }

  return (
    <p role="status" className="text-auth-body text-muted">
      Signing you in...
    </p>
  );
}
