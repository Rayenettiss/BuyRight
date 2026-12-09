"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ComponentType, type SVGProps } from "react";

import {
  CartIcon,
  GridIcon,
  HeartIcon,
  LogOutIcon,
  SearchIcon,
  SettingsIcon,
  WalletIcon,
  XIcon,
} from "@/components/ui/icons";
import { STATUSES } from "@/lib/onboarding/schemas";
import { useAuth } from "@/lib/auth/useAuth";
import type { components } from "@/types/api";

type Profile = components["schemas"]["ProfileOut"];

const NAV: { label: string; href: string; Icon: ComponentType<SVGProps<SVGSVGElement>> }[] = [
  { label: "Discover", href: "/", Icon: GridIcon },
  { label: "Results", href: "/results", Icon: CartIcon },
  { label: "Search", href: "/search", Icon: SearchIcon },
  { label: "Wishlist", href: "/wishlist", Icon: HeartIcon },
  { label: "Wallet", href: "/wallet", Icon: WalletIcon },
  { label: "Settings", href: "/settings", Icon: SettingsIcon },
];

function isActive(pathname: string, href: string): boolean {
  if (href === "/") return pathname === "/";
  // Results also covers the product pages opened from it.
  if (href === "/results") return pathname === "/results" || pathname.startsWith("/products/");
  return pathname === href || pathname.startsWith(`${href}/`);
}

function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .map((part) => part[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();
}

interface AppSidebarProps {
  profile: Profile | null;
  /** Drawer state below the md breakpoint; always visible from md up. */
  open: boolean;
  onClose: () => void;
}

export function AppSidebar({ profile, open, onClose }: AppSidebarProps) {
  const pathname = usePathname();
  const { logout } = useAuth();
  const [signingOut, setSigningOut] = useState(false);

  const name = profile?.full_name?.trim() || "";
  const status = STATUSES.find((item) => item.value === profile?.status)?.label ?? "";

  async function handleLogout() {
    setSigningOut(true);
    await logout();
  }

  return (
    <>
      {/* Backdrop of the mobile drawer */}
      <div
        aria-hidden="true"
        onClick={onClose}
        className={`fixed inset-0 z-30 bg-ink/40 md:hidden ${open ? "block" : "hidden"}`}
      />

      <aside
        aria-label="Main menu"
        className={`fixed inset-y-0 left-0 z-40 flex w-60 shrink-0 flex-col border-r border-line bg-surface transition-transform md:static md:translate-x-0 ${
          open ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex h-19 items-center justify-between px-5">
          <Link href="/" className="flex items-center gap-2.5" aria-label="BuyRight, go to Discover">
            <Image src="/images/logo.png" alt="" width={40} height={40} className="size-10" priority />
            <span className="font-display text-heading-3 text-ink">BuyRight</span>
          </Link>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close menu"
            className="flex size-10 items-center justify-center rounded-md text-muted hover:bg-page md:hidden"
          >
            <XIcon className="size-5" />
          </button>
        </div>

        <nav className="flex-1 px-4 pt-6" aria-label="Pages">
          <p className="px-3 pb-3 text-small font-semibold uppercase tracking-wide text-muted">Menu</p>
          <ul className="flex flex-col gap-1">
            {NAV.map(({ label, href, Icon }) => {
              const active = isActive(pathname, href);
              return (
                <li key={href}>
                  <Link
                    href={href}
                    aria-current={active ? "page" : undefined}
                    className={`relative flex items-center gap-3 rounded-md px-3 py-2.5 text-body transition-colors focus-visible:outline-2 focus-visible:outline-focus ${
                      active
                        ? "bg-selected font-semibold text-primary-hover"
                        : "text-ink-secondary hover:bg-page hover:text-ink"
                    }`}
                  >
                    {active ? (
                      <span aria-hidden="true" className="absolute inset-y-1.5 left-0 w-0.5 rounded-pill bg-primary-hover" />
                    ) : null}
                    <Icon className="size-5 shrink-0" />
                    {label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>

        <div className="flex items-center gap-3 border-t border-line px-4 py-3">
          <span
            aria-hidden="true"
            className="flex size-10 shrink-0 items-center justify-center rounded-pill bg-primary-hover text-small font-semibold text-on-primary"
          >
            {name ? initials(name) : "?"}
          </span>
          <div className="min-w-0 flex-1">
            <p className="truncate text-small font-semibold text-ink">{name || "Your profile"}</p>
            {status ? <p className="truncate text-small text-muted">{status}</p> : null}
          </div>
          <button
            type="button"
            onClick={handleLogout}
            disabled={signingOut}
            aria-label="Sign out"
            title="Sign out"
            className="flex size-10 shrink-0 items-center justify-center rounded-md text-muted transition-colors hover:bg-page hover:text-ink disabled:opacity-60"
          >
            <LogOutIcon className="size-5" />
          </button>
        </div>
      </aside>
    </>
  );
}
