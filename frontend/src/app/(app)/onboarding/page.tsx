"use client";

import { Suspense } from "react";
import { useRouter } from "next/navigation";
import { OnboardingWizard } from "@/components/onboarding/OnboardingWizard";

export default function OnboardingPage() {
  // cacheComponents keeps pages mounted between visits. The wizard holds the
  // current screen in state and reads ?step= when it mounts, so each fresh visit
  // ("Finish setup", "Set your budget") must start a new wizard; back/forward
  // still restores the one the user left.
  const { bfcacheId } = useRouter();
  // useSearchParams in the wizard needs a Suspense boundary when prerendering.
  return (
    <Suspense fallback={null}>
      <OnboardingWizard key={bfcacheId} />
    </Suspense>
  );
}
