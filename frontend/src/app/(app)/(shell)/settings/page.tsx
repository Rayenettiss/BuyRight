import { Suspense } from "react";
import { SettingsClient } from "@/components/settings/SettingsClient";

export default function SettingsPage() {
  // useSearchParams (?tab=) needs a Suspense boundary with Cache Components.
  return (
    <Suspense fallback={null}>
      <SettingsClient />
    </Suspense>
  );
}
