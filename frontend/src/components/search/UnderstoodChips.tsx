"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { getCategories } from "@/lib/api/onboarding";
import { chipsOf, withoutChip, type Chip } from "@/lib/search/chips";
import type { SearchParamsState } from "@/lib/search/params";

const CATEGORIES_KEY = ["catalog", "categories"] as const;
const CHIP =
  "inline-flex min-h-10 items-center gap-1 rounded-pill border border-line bg-selected pl-3 pr-0 text-small font-semibold text-ink";

/**
 * "We understood:" the constraints read from the user's sentence, shown above the
 * results. Each chip can be removed, and the price chip edited; either runs a new
 * search (onChange gets the new state). Shown only for an understood sentence.
 */
export function UnderstoodChips({
  state,
  onChange,
}: {
  state: SearchParamsState;
  onChange: (next: SearchParamsState) => void;
}) {
  const categories = useQuery({ queryKey: CATEGORIES_KEY, queryFn: getCategories });
  const categoryName = categories.data?.find((category) => category.id === state.categoryId)?.name ?? null;
  const chips = chipsOf(state, categoryName);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");

  if (chips.length === 0) return null;

  function startEdit(chip: Chip) {
    setDraft(chip.value);
    setEditing(true);
  }

  function commit() {
    const value = Number(draft);
    setEditing(false);
    if (draft.trim() === "" || !Number.isFinite(value) || value < 0) return;
    if (value !== state.maxPrice) onChange({ ...state, maxPrice: value });
  }

  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-small font-semibold text-ink-secondary">We understood:</span>
        <ul aria-label="What we understood" className="flex flex-wrap gap-2">
          {chips.map((chip) => {
            const key = `${chip.kind}:${chip.value}`;
            const isPrice = chip.kind === "max_price";
            return (
              <li key={key} className={CHIP} data-chip={chip.kind}>
                {isPrice && editing ? (
                  <input
                    autoFocus
                    type="number"
                    min={0}
                    step="any"
                    aria-label="Maximum price in DT"
                    value={draft}
                    onChange={(event) => setDraft(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") {
                        event.preventDefault();
                        commit();
                      } else if (event.key === "Escape") {
                        setEditing(false);
                      }
                    }}
                    onBlur={() => setEditing(false)}
                    className="h-10 w-24 rounded-sm border border-line bg-surface px-2 text-small text-ink focus:border-focus focus:outline-none"
                  />
                ) : isPrice ? (
                  <button type="button" title="Click to change the price" onClick={() => startEdit(chip)} className="py-1 hover:underline">
                    {chip.label}
                  </button>
                ) : (
                  <span className="py-1">{chip.label}</span>
                )}
                <button
                  type="button"
                  aria-label={`Remove ${chip.label}`}
                  onClick={() => onChange(withoutChip(state, chip))}
                  className="flex size-10 items-center justify-center rounded-pill text-ink-secondary hover:bg-page hover:text-ink"
                >
                  <span aria-hidden="true">×</span>
                </button>
              </li>
            );
          })}
        </ul>
      </div>
      {state.ai ? (
        <p className="text-small text-muted">Read by AI, check it. Verdicts are always computed by BuyRight&apos;s rules.</p>
      ) : null}
    </div>
  );
}
