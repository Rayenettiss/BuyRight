"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { BrandLogo } from "@/components/ui/BrandLogo";
import { AuthBrandPanel } from "./AuthBrandPanel";

const COPY = {
  "/login": {
    title: "Welcome back",
    subtitle: "Enter your email and password to access your account.",
  },
  "/register": {
    title: "Get started now",
    subtitle: "Please enter your details to create an account.",
  },
} as const;

const TAB =
  "flex h-[50px] w-[116px] items-center justify-center rounded-pill text-heading-3 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";

/**
 * Persistent frame of /login and /register. It lives in the (auth) layout, so
 * switching tabs (next/link, client navigation) only swaps the title and the
 * form: the card, the toggle and the right panel are never remounted.
 */
export function AuthShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const isRegister = pathname.startsWith("/register");
  const copy = isRegister ? COPY["/register"] : COPY["/login"];

  return (
    <main className="flex min-h-screen justify-center bg-page sm:items-center sm:p-4">
      <div className="relative grid w-full max-w-[1300px] bg-card sm:rounded-[15px] lg:min-h-[900px] lg:grid-cols-[1fr_clamp(400px,calc(100%-560px),700px)]">
        <section className="flex flex-col items-center px-5 pt-8 pb-10 sm:px-8 lg:pt-[148px]">
          <div className="mb-8 self-start lg:absolute lg:top-10 lg:left-8 lg:mb-0">
            <BrandLogo />
          </div>
          <div className="flex w-full max-w-[471px] flex-col items-center gap-[25px]">
            <nav
              aria-label="Account"
              className="flex h-[60px] w-[245px] items-center rounded-pill bg-field py-[5px] pr-[6px] pl-[7px]"
            >
              <Link
                href="/login"
                prefetch
                aria-current={isRegister ? undefined : "page"}
                className={`${TAB} ${isRegister ? "text-primary-hover" : "bg-primary-hover text-selected shadow-toggle"}`}
              >
                Login
              </Link>
              <Link
                href="/register"
                prefetch
                aria-current={isRegister ? "page" : undefined}
                className={`${TAB} ${isRegister ? "bg-primary-hover text-selected shadow-toggle" : "text-primary-hover"}`}
              >
                Sign up
              </Link>
            </nav>
            <div className="flex w-full flex-col items-center gap-1 text-center lg:h-[109px]">
              <h1 className="font-display text-[40px] leading-[44px] font-bold tracking-[-0.8px] text-ink sm:text-display">
                {copy.title}
              </h1>
              <p className="text-body text-muted">{copy.subtitle}</p>
            </div>
            {children}
          </div>
        </section>
        <AuthBrandPanel />
      </div>
    </main>
  );
}
