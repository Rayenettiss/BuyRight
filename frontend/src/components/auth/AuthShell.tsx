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
  "flex h-[50px] w-[116px] items-center justify-center rounded-pill text-auth-label transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";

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
    <main className="flex min-h-dvh items-center justify-center bg-page p-3 sm:p-4 lg:p-[clamp(1rem,3.5dvh,2.5rem)]">
      <div className="grid w-full max-w-[1300px] rounded-[15px] bg-card lg:min-h-[min(900px,calc(100dvh-clamp(2rem,7dvh,5rem)))] lg:grid-cols-2">
        <section className="flex min-w-0 flex-col items-center px-4 py-[clamp(1rem,3.5dvh,2.5rem)] sm:px-8">
          <div className="self-center lg:self-start">
            <BrandLogo />
          </div>
          <div className="my-auto flex w-full max-w-[471px] flex-col items-center gap-(--gap-auth) pt-[clamp(0.75rem,3dvh,3rem)] pb-[clamp(0.25rem,2dvh,1.5rem)]">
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
            <div className="flex w-full flex-col items-center gap-[clamp(0.5rem,1.2dvh,0.75rem)] text-center">
              <h1 className="font-display text-auth-title text-ink">{copy.title}</h1>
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
