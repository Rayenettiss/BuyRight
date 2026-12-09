"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { usePathname } from "next/navigation";

import { NotificationBell } from "@/components/app/NotificationBell";
import { ArrowRightIcon, CameraIcon, ChevronDownIcon, MenuIcon, SearchIcon, WalletIcon } from "@/components/ui/icons";

import { spendView, TONE_TEXT, type SpendSummary, type SpendTone } from "@/lib/budget/spend";

/** The parts of GET /me/financial-summary the chip shows (rules 2 and 4). */
export type HeaderSummary = SpendSummary;

const CHIP_BG: Record<SpendTone, string> = {
  normal: "bg-selected hover:bg-line",
  warn: "bg-signal-stretch-tint hover:bg-line",
  danger: "bg-signal-over-tint hover:bg-line",
};
const DOT: Record<Exclude<SpendTone, "normal">, string> = {
  warn: "bg-signal-stretch",
  danger: "bg-signal-over",
};

interface AppHeaderProps {
  onOpenMenu: () => void;
  /** Money and budget screens saved: the amount means something (rule 20). */
  hasVerdicts: boolean;
  /** GET /me/financial-summary, once loaded. */
  summary: HeaderSummary | undefined;
  loading: boolean;
  /** Where "Set your budget" leads: the first of the money or budget screens still to do. */
  budgetHref: string;
}

export function AppHeader({ onOpenMenu, hasVerdicts, summary, loading, budgetHref }: AppHeaderProps) {
  const router = useRouter();
  const [query, setQuery] = useState("");

  // Opens the search page, which runs the search (M6-10).
  function handleSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = query.trim();
    router.push(text ? `/search?q=${encodeURIComponent(text)}` : "/search");
  }

  return (
    <header className="flex h-19 shrink-0 items-center gap-3 border-b border-line bg-surface px-4 md:px-8">
      <button
        type="button"
        onClick={onOpenMenu}
        aria-label="Open menu"
        className="rounded-md p-2 text-ink-secondary hover:bg-page md:hidden"
      >
        <MenuIcon className="size-6" />
      </button>

      <form role="search" onSubmit={handleSearch} className="relative min-w-0 flex-1 md:max-w-md">
        <SearchIcon className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
        <label htmlFor="app-search" className="sr-only">
          Search products
        </label>
        <input
          id="app-search"
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search products, or search by photo"
          className="h-11 w-full rounded-md border border-line bg-page pl-9 pr-11 text-small text-ink placeholder:text-muted focus:border-focus focus:bg-surface focus:outline-none"
        />
        <button
          type="button"
          disabled
          aria-label="Search by photo (coming soon)"
          title="Search by photo (coming soon)"
          className="absolute right-2 top-1/2 -translate-y-1/2 rounded-sm p-1.5 text-ink-secondary disabled:cursor-not-allowed"
        >
          <CameraIcon className="size-4" />
        </button>
      </form>

      <div className="ml-auto flex shrink-0 items-center gap-2">
        <NotificationBell />
        {loading ? (
          <span aria-hidden="true" className="block h-12 w-36 animate-pulse rounded-pill bg-selected" />
        ) : hasVerdicts && summary ? (
          <SpendChip summary={summary} />
        ) : (
          <Link
            href={budgetHref}
            className="flex items-center gap-3 rounded-pill bg-selected py-1.5 pl-1.5 pr-3 sm:pr-5 transition-colors hover:bg-line"
          >
            <span className="hidden size-9 items-center justify-center rounded-pill bg-surface text-ink sm:flex">
              <WalletIcon className="size-5" />
            </span>
            <span className="flex flex-col leading-tight">
              <span className="hidden text-small font-semibold text-ink-secondary sm:block">Available to spend</span>
              <span className="text-small font-semibold text-primary">Set your budget</span>
            </span>
          </Link>
        )}
      </div>
    </header>
  );
}

/** "Can spend now": the same rule as the verdicts; the details open in a popover. */
function SpendChip({ summary }: { summary: HeaderSummary }) {
  const view = spendView(summary);
  const pathname = usePathname();
  // Closes on navigation, like the drawer in AppShell: it remembers the page it opened on.
  const [openOn, setOpenOn] = useState<string | null>(null);
  const open = openOn === pathname;
  const close = () => setOpenOn(null);
  const wrapRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const panelId = useId();
  const titleId = useId();

  useEffect(() => {
    if (!open) return;
    panelRef.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpenOn(null);
        buttonRef.current?.focus();
      }
    };
    const onPointer = (e: PointerEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) setOpenOn(null);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [open]);

  return (
    <div
      ref={wrapRef}
      className="relative"
      onBlur={(e) => {
        if (open && !wrapRef.current?.contains(e.relatedTarget as Node | null)) close();
      }}
    >
      <button
        ref={buttonRef}
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpenOn(open ? null : pathname)}
        className={`flex min-h-11 items-center gap-2 rounded-pill py-1.5 pl-3 pr-3 transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus sm:gap-3 sm:pl-1.5 sm:pr-4 ${CHIP_BG[view.tone]}`}
      >
        <span className="hidden size-9 items-center justify-center rounded-pill bg-surface text-ink sm:flex">
          <WalletIcon className="size-5" />
        </span>
        <span className="sr-only text-small font-semibold text-ink-secondary sm:not-sr-only">{view.label}</span>
        {view.tone !== "normal" ? (
          <span aria-hidden="true" className={`size-2 rounded-pill ${DOT[view.tone]}`} />
        ) : null}
        <span className={`whitespace-nowrap text-small font-semibold tabular-nums ${TONE_TEXT[view.tone]}`}>
          {view.amount}
        </span>
        {view.tone !== "normal" ? <span className="sr-only">{view.reason}</span> : null}
        <ChevronDownIcon className={`size-4 text-ink-secondary transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open ? (
        <div
          id={panelId}
          ref={panelRef}
          role="dialog"
          aria-labelledby={titleId}
          tabIndex={-1}
          className="absolute right-0 top-full z-20 mt-2 w-80 max-w-[calc(100vw-2rem)] rounded-lg border border-line bg-surface p-4 shadow-raised focus:outline-none"
        >
          <div className="flex items-baseline justify-between gap-4">
            <p id={titleId} className="text-small font-semibold text-ink">
              {view.label}
            </p>
            <p className={`text-body font-semibold tabular-nums ${TONE_TEXT[view.tone]}`}>{view.amount}</p>
          </div>
          {view.tone !== "normal" ? <p className={`mt-1 text-small ${TONE_TEXT[view.tone]}`}>{view.reason}</p> : null}
          <dl className="mt-3 flex flex-col gap-3 border-t border-line pt-3">
            {view.rows.map((row) => (
              <div key={row.label} className="grid grid-cols-[1fr_auto] gap-x-4">
                <dt className="text-small text-ink-secondary">{row.label}</dt>
                <dd className={`text-small font-semibold tabular-nums ${TONE_TEXT[row.tone]}`}>{row.value}</dd>
                {row.note ? <dd className="col-span-2 text-small text-muted">{row.note}</dd> : null}
              </div>
            ))}
          </dl>
          <div className="mt-4 flex items-center justify-between border-t border-line pt-3 text-small font-semibold">
            <Link
              href="/settings?tab=budget"
              onClick={close}
              className="inline-flex items-center gap-1 text-primary hover:underline"
            >
              Edit budget <ArrowRightIcon className="size-4" />
            </Link>
            <Link href="/wallet" onClick={close} className="text-ink-secondary hover:underline">
              Open wallet
            </Link>
          </div>
        </div>
      ) : null}
    </div>
  );
}
