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
  "flex h-full flex-1 items-center justify-center rounded-pill text-auth-label transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";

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
    <main className="flex min-h-dvh items-center justify-center bg-page p-(--auth-page-pad)">
      <div className="auth-card grid rounded-(--auth-card-radius) bg-card lg:grid-cols-2">
        <section className="flex min-w-0 flex-col items-center px-(--auth-section-px) py-(--auth-section-py)">
          <div className="self-center lg:self-start">
            <BrandLogo />
          </div>
          <div className="my-auto flex w-full max-w-(--auth-form-w) flex-col items-center gap-(--auth-gap) pt-(--auth-gap)">
            <nav
              aria-label="Account"
              className="flex h-(--auth-toggle-h) w-(--auth-toggle-w) max-w-full items-center rounded-pill bg-field p-(--auth-toggle-pad)"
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
            <div className="flex w-full flex-col items-center gap-(--auth-title-gap) text-center">
              <h1 className="font-display text-auth-title text-ink">{copy.title}</h1>
              <p className="text-auth-body text-muted">{copy.subtitle}</p>
            </div>
            {children}
          </div>
        </section>
        <AuthBrandPanel />
      </div>
    </main>
  );
}
