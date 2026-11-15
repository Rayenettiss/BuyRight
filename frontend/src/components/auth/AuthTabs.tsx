import Link from "next/link";

interface AuthTabsProps {
  active: "login" | "register";
}

const BASE =
  "flex h-10 flex-1 items-center justify-center rounded-pill px-6 text-small font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";

export function AuthTabs({ active }: AuthTabsProps) {
  return (
    <nav
      aria-label="Account"
      className="flex w-full max-w-xs gap-1 rounded-pill border border-line bg-surface p-1"
    >
      <Link
        href="/login"
        aria-current={active === "login" ? "page" : undefined}
        className={`${BASE} ${active === "login" ? "bg-primary-hover text-on-primary" : "text-ink-secondary hover:text-ink"}`}
      >
        Login
      </Link>
      <Link
        href="/register"
        aria-current={active === "register" ? "page" : undefined}
        className={`${BASE} ${active === "register" ? "bg-primary-hover text-on-primary" : "text-ink-secondary hover:text-ink"}`}
      >
        Sign up
      </Link>
    </nav>
  );
}
