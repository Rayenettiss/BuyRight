"use client";

import React from "react";
import type { FinancialSummary } from "@/types/jobs";

interface AppHeaderProps {
  financialSummary?: FinancialSummary | null;
}

export function AppHeader({ financialSummary }: AppHeaderProps) {
  const availableAmount =
    financialSummary?.available !== undefined
      ? `${Number(financialSummary.available).toLocaleString("fr-FR", {
          minimumFractionDigits: 0,
          maximumFractionDigits: 3,
        })} DT`
      : "330 DT";

  return (
    <header className="h-16 w-full border-b border-slate-200 bg-white px-6 flex items-center justify-between shrink-0">
      {/* Search Bar */}
      <div className="relative w-full max-w-md">
        <span className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-slate-400">
          <svg
            className="w-4 h-4"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M21 21l-4.35-4.35m1.85-5.15a7 7 0 11-14 0 7 7 0 0114 0z"
            />
          </svg>
        </span>
        <input
          type="text"
          placeholder="Search products, or search by photo"
          className="w-full bg-slate-50 hover:bg-slate-100/70 focus:bg-white text-xs text-slate-800 placeholder-slate-400 pl-10 pr-10 py-2.5 rounded-xl border border-slate-200 focus:outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 transition-colors"
        />
        <button
          type="button"
          aria-label="Search by photo"
          className="absolute inset-y-0 right-0 pr-3.5 flex items-center text-slate-400 hover:text-slate-600 transition-colors"
        >
          <svg
            className="w-4 h-4"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={1.75}
              d="M3 9a2 2 0 012-2h.93a2 2 0 001.664-.89l.812-1.22A2 2 0 0110.07 4h3.86a2 2 0 011.664.89l.812 1.22A2 2 0 0018.07 7H19a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2V9z"
            />
            <circle cx="12" cy="13" r="3" strokeWidth={1.75} />
          </svg>
        </button>
      </div>

      {/* Available to spend Badge */}
      <div className="flex items-center gap-3 bg-blue-50/60 border border-blue-100 rounded-xl px-4 py-2">
        <div className="w-6 h-6 rounded-lg bg-blue-100 text-blue-700 flex items-center justify-center shrink-0">
          <svg
            className="w-3.5 h-3.5"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={1.8}
              d="M3 10h18M7 15h1m4 0h1m-7 4h12a3 3 0 003-3V8a3 3 0 00-3-3H6a3 3 0 00-3 3v8a3 3 0 003 3z"
            />
          </svg>
        </div>
        <div className="flex flex-col text-right">
          <span className="text-[10px] uppercase font-semibold tracking-wider text-slate-500">
            Available to spend
          </span>
          <span className="text-xs font-bold text-slate-900 leading-tight">
            {availableAmount}
          </span>
        </div>
      </div>
    </header>
  );
}
