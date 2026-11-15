import type { ReactNode } from "react";
import { BrandLogo } from "@/components/ui/BrandLogo";
import { AuthBrandPanel } from "./AuthBrandPanel";
import { AuthTabs } from "./AuthTabs";

interface AuthCardProps {
  active: "login" | "register";
  title: string;
  subtitle: string;
  children: ReactNode;
}

export function AuthCard({ active, title, subtitle, children }: AuthCardProps) {
  return (
    <main className="flex min-h-screen items-stretch justify-center bg-page md:items-center md:p-8">
      <div className="grid w-full max-w-6xl overflow-hidden bg-surface md:min-h-176 md:grid-cols-2 md:rounded-lg md:border md:border-line">
        <section className="flex flex-col gap-8 p-6 sm:p-12">
          <BrandLogo />
          <div className="flex flex-col gap-6">
            <AuthTabs active={active} />
            <div className="flex flex-col gap-2">
              <h1 className="font-display text-heading-1 text-ink">{title}</h1>
              <p className="text-body text-muted">{subtitle}</p>
            </div>
            {children}
          </div>
        </section>
        <AuthBrandPanel />
      </div>
    </main>
  );
}
