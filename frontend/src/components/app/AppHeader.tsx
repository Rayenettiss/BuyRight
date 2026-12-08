"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { CameraIcon, MenuIcon, SearchIcon, WalletIcon } from "@/components/ui/icons";

import { formatDt } from "@/lib/budget/format";
import { spendLine, type SpendSummary } from "@/lib/budget/spend";

/** The parts of GET /me/financial-summary the chip shows (rules 2 and 4). */
export interface HeaderSummary extends SpendSummary {
  wallet_balance: string;
  savings: string;
  instalments_before_next_payday: string;
  negative_available_warning: boolean;
}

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

      <div className="ml-auto shrink-0">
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


/** "You can spend": the same rule as the verdicts, with the reason underneath. */
function SpendChip({ summary }: { summary: HeaderSummary }) {
  const line = spendLine(summary);
  const breakdown = `Wallet ${formatDt(summary.wallet_balance)} − savings ${formatDt(summary.savings)} − instalments before payday ${formatDt(summary.instalments_before_next_payday)} = ${formatDt(summary.available)} available`;

  return (
    <Link
      href="/wallet"
      title={line.detail ? `${breakdown}. ${line.detail}.` : breakdown}
      aria-label={`${line.label}: ${line.amount}.${line.detail ? ` ${line.detail}.` : ""} Open the wallet.`}
      className={`flex items-center gap-3 rounded-pill py-1.5 pl-1.5 pr-3 transition-colors sm:pr-5 ${
        line.warn ? "bg-signal-over-tint hover:bg-line" : "bg-selected hover:bg-line"
      }`}
    >
      <span className="hidden size-9 items-center justify-center rounded-pill bg-surface text-ink sm:flex">
        <WalletIcon className="size-5" />
      </span>
      <span className="flex flex-col leading-tight">
        <span className="hidden text-small font-semibold text-ink-secondary sm:block">{line.label}</span>
        <span className={`text-small font-semibold tabular-nums ${line.warn ? "text-signal-over" : "text-ink"}`}>
          {line.amount}
        </span>
        {line.detail ? <span className="hidden text-label text-muted lg:block">{line.detail}</span> : null}
      </span>
    </Link>
  );
}
