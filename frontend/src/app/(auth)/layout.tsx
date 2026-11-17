import { AuthShell } from "@/components/auth/AuthShell";
import { GuestGuard } from "@/components/auth/GuestGuard";
import type { ReactNode } from "react";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <GuestGuard>
      <AuthShell>{children}</AuthShell>
    </GuestGuard>
  );
}
