"use client";

import { GoogleIcon } from "@/components/ui/icons";
import { API_URL } from "@/lib/api/config";

/** "Or, Login With" divider and the Google button (browser redirect to the backend). */
export function SocialLogin() {
  const goToGoogle = () => {
    // Full browser navigation to the FastAPI backend (external origin, not a Next.js route).
    const target = new URL("/api/v1/auth/oauth/google", API_URL || window.location.origin);
    window.location.assign(target.toString());
  };

  return (
    <>
      <div className="flex items-center justify-center gap-[6px]" role="separator">
        <span aria-hidden="true" className="h-px flex-1 bg-muted sm:w-40 sm:flex-none" />
        <span className="text-body whitespace-nowrap text-muted">Or, Login With</span>
        <span aria-hidden="true" className="h-px flex-1 bg-muted sm:w-40 sm:flex-none" />
      </div>
      <button
        type="button"
        onClick={goToGoogle}
        className="flex h-12 w-full items-center justify-center gap-[10px] rounded-[10px] bg-google text-body text-ink transition-colors hover:bg-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
      >
        <GoogleIcon className="size-6" />
        Continue with google
      </button>
    </>
  );
}
