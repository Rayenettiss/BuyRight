import type { ReactNode } from "react";
import { AppShell } from "@/components/app/AppShell";

/**
 * Pages with the sidebar and header (Figma "Template page").
 * The onboarding wizard stays outside this group: it has its own full-page layout.
 */
export default function ShellLayout({ children }: { children: ReactNode }) {
  return <AppShell>{children}</AppShell>;
}
