"use client";

import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ArrowRightIcon, CameraIcon, RefreshIcon, SearchIcon } from "@/components/ui/icons";
import { clearSearchHistory, getSearchHistory, searchQueryKeys } from "@/lib/api/search";
import { formatResultCount, formatSearchDate, searchAgainHref } from "@/lib/search/format";
import type { SearchHistoryItem } from "@/types/search";

const RECENT_COUNT = 5;

export function historyItemHref(item: Pick<SearchHistoryItem, "id">): string {
  return `/search/history/${item.id}`;
}

function SearchTypeIcon({ type }: { type: SearchHistoryItem["type"] }) {
  const Icon = type === "photo" ? CameraIcon : SearchIcon;
  return (
    <span className="flex size-10 shrink-0 items-center justify-center rounded-md bg-page text-ink-secondary">
      <Icon className="size-5" />
    </span>
  );
}

/** Icon link that runs a saved text search again (fresh prices and verdicts, no new history row). */
export function SearchAgainLink({ item }: { item: SearchHistoryItem }) {
  const href = searchAgainHref(item);
  if (!href) return null;
  return (
    <Link
      href={href}
      aria-label={`Search again for "${item.label}"`}
      title="Search again"
      className="flex size-10 shrink-0 items-center justify-center rounded-md text-muted transition-colors hover:bg-page hover:text-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
    >
      <RefreshIcon className="size-4" />
    </Link>
  );
}

export function HistoryRow({ item, compact = false }: { item: SearchHistoryItem; compact?: boolean }) {
  return (
    <Link
      href={historyItemHref(item)}
      aria-label={`View the results of "${item.label}"`}
      className="flex items-center gap-3 rounded-md px-2 py-3 transition-colors hover:bg-page focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
    >
      {compact ? null : <SearchTypeIcon type={item.type} />}
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="truncate text-body font-semibold text-ink">{item.label}</span>
        <span className="text-small text-muted">
          {formatSearchDate(item.created_at)}
          {compact ? <span className="font-semibold text-primary"> · View results</span> : null}
        </span>
      </span>
      {compact ? null : (
        <span className="hidden shrink-0 text-small text-muted sm:block">
          {item.type === "photo" ? "Photo search" : formatResultCount(item.result_count)}
          <span className="ml-2 font-semibold text-primary">View results</span>
        </span>
      )}
      <ArrowRightIcon className="size-4 shrink-0 text-muted" />
    </Link>
  );
}

/** "Recent searches" card: the newest searches, a link to the full history and Clear history. */
export function RecentSearches({ compact = false }: { compact?: boolean }) {
  const queryClient = useQueryClient();
  const historyQuery = useQuery({
    queryKey: searchQueryKeys.historyList(1, RECENT_COUNT),
    queryFn: () => getSearchHistory(1, RECENT_COUNT),
  });
  const clearMutation = useMutation({
    mutationFn: clearSearchHistory,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: searchQueryKeys.history }),
  });

  const items = historyQuery.data?.items ?? [];
  const total = historyQuery.data?.total ?? 0;

  return (
    <section aria-labelledby="recent-searches" className="rounded-lg border border-line bg-surface p-5 shadow-card">
      <div className="flex items-center justify-between gap-3">
        <h2 id="recent-searches" className="font-display text-heading-3 text-ink">
          Recent searches
        </h2>
        {items.length > 0 ? (
          <button
            type="button"
            onClick={() => clearMutation.mutate()}
            disabled={clearMutation.isPending}
            className="inline-flex min-h-10 items-center text-small font-semibold text-primary hover:underline disabled:opacity-60"
          >
            {clearMutation.isPending ? "Clearing…" : "Clear history"}
          </button>
        ) : null}
      </div>
      {compact ? null : <p className="mt-1 text-small text-muted">Your latest searches, all in one place.</p>}

      {historyQuery.isLoading ? (
        <div aria-busy="true" aria-label="Loading recent searches" className="mt-4 space-y-3">
          {Array.from({ length: 3 }, (_, index) => (
            <div key={index} className="h-12 animate-pulse rounded-md bg-card" />
          ))}
        </div>
      ) : null}

      {historyQuery.isError ? (
        <p className="mt-4 text-small text-muted">
          We couldn&rsquo;t load your searches.{" "}
          <button type="button" onClick={() => void historyQuery.refetch()} className="font-semibold text-primary hover:underline">
            Try again
          </button>
        </p>
      ) : null}

      {clearMutation.isError ? (
        <p role="alert" className="mt-3 text-small text-signal-over">
          The history could not be cleared. Try again.
        </p>
      ) : null}

      {historyQuery.data && items.length === 0 ? (
        <p className="mt-4 text-small text-muted">No searches yet. Your searches will appear here.</p>
      ) : null}

      {items.length > 0 ? (
        <ul className="mt-3 divide-y divide-line">
          {items.map((item) => (
            <li key={item.id} className="flex items-center gap-1">
              <div className="min-w-0 flex-1">
                <HistoryRow item={item} compact={compact} />
              </div>
              <SearchAgainLink item={item} />
            </li>
          ))}
        </ul>
      ) : null}

      {items.length > 0 ? (
        <Link href="/search/history" className="mt-3 inline-flex text-small font-semibold text-primary hover:underline">
          {total > RECENT_COUNT ? `See all ${total} searches` : "Manage your history"}
        </Link>
      ) : null}
    </section>
  );
}
