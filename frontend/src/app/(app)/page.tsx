import { AppShell } from "@/components/app/AppShell";
import { ScanScreen } from "@/components/scan/ScanScreen";

export default function HomePage() {
  return (
    <AppShell>
      <ScanScreen />
    </AppShell>
  );
}
