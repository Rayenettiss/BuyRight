"use client";

import Link from "next/link";
import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { PageContainer, PageHeader, PRIMARY_LINK, SECONDARY_LINK } from "@/components/app/PageContainer";
import { HistoryRow, SearchAgainLink } from "@/components/search/RecentSearches";
import { Button } from "@/components/ui/Button";
import { XIcon } from "@/components/ui/icons";
import {
  clearSearchHistory,
  deleteSearch,
  getSearchHistory,
  searchQueryKeys,
} from "@/lib/api/search";

const PAGE_SIZE = 20;

/** /search/history: every past search, newest first; delete one or clear all. */
export function SearchHistoryClient() {
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const [confirmClear, setConfirmClear] = useState(false);

  const historyQuery = useQuery({
    queryKey: searchQueryKeys.historyList(page, PAGE_SIZE),
    queryFn: () => getSearchHistory(page, PAGE_SIZE),
    placeholderData: keepPreviousData,
  });

  const refresh = () => queryClient.invalidateQueries({ queryKey: searchQueryKeys.history });
  const deleteMutation = useMutation({
    mutationFn: deleteSearch,
    onSuccess: async () => {
      // Deleting the last search of a page: go back one page.
      if (page > 1 && historyQuery.data?.items.length === 1) setPage(page - 1);
      await refresh();
    },
  });
  const clearMutation = useMutation({
    mutationFn: clearSearchHistory,
    onSuccess: async () => {
      setConfirmClear(false);
      setPage(1);
      await refresh();
    },
  });

  const data = historyQuery.data;
  const pageCount = data ? Math.ceil(data.total / PAGE_SIZE) : 0;

  return (
    <PageContainer>
      <PageHeader
        title="Search history"
        description="Your searches stay here so you can come back to a comparison later."
        actions={
          <Link href="/search" className={SECONDARY_LINK}>
            New search
          </Link>
        }
      />

      {historyQuery.isLoading ? (
        <div aria-busy="true" aria-label="Loading your searches" className="space-y-3">
          {Array.from({ length: 4 }, (_, index) => (
            <div key={index} className="h-16 animate-pulse rounded-lg bg-card" />
          ))}
        </div>
      ) : null}

      {historyQuery.isError && !data ? (
        <section className="rounded-lg border border-line bg-surface px-6 py-12 text-center">
          <h2 className="font-display text-heading-3 text-ink">We couldn&rsquo;t load your searches</h2>
          <p className="mx-auto mt-2 max-w-lg text-body text-muted">Try again in a moment.</p>
          <Button className="mx-auto mt-6 max-w-xs" onClick={() => void historyQuery.refetch()}>
            Try again
          </Button>
        </section>
      ) : null}

      {data && data.total === 0 ? (
        <section className="rounded-lg border border-line bg-surface px-6 py-12 text-center">
          <h2 className="font-display text-heading-3 text-ink">No searches yet</h2>
          <p className="mx-auto mt-2 max-w-lg text-body text-muted">
            Every search you run is saved here with the products it found.
          </p>
          <Link href="/search" className={`${PRIMARY_LINK} mt-6`}>
            Search products
          </Link>
        </section>
      ) : null}

      {data && data.total > 0 ? (
        <section className="rounded-lg border border-line bg-surface p-5 shadow-card">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-small text-muted">
              {data.total} {data.total === 1 ? "search" : "searches"}
            </p>
            {confirmClear ? (
              <div role="group" aria-label="Confirm clearing the history" className="flex items-center gap-3">
                <span className="text-small text-ink">Delete every search?</span>
                <button
                  type="button"
                  onClick={() => clearMutation.mutate()}
                  disabled={clearMutation.isPending}
                  className="inline-flex min-h-10 items-center text-small font-semibold text-signal-over hover:underline disabled:opacity-60"
                >
                  {clearMutation.isPending ? "Clearing…" : "Yes, clear all"}
                </button>
                <button
                  type="button"
                  onClick={() => setConfirmClear(false)}
                  className="inline-flex min-h-10 items-center text-small font-semibold text-ink-secondary hover:underline"
                >
                  Cancel
                </button>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => setConfirmClear(true)}
                className="inline-flex min-h-10 items-center text-small font-semibold text-primary hover:underline"
              >
                Clear history
              </button>
            )}
          </div>

          {deleteMutation.isError || clearMutation.isError ? (
            <p role="alert" className="mt-3 text-small text-signal-over">
              That didn&rsquo;t work. Try again.
            </p>
          ) : null}

          <ul className="mt-3 divide-y divide-line">
            {data.items.map((item) => (
              <li key={item.id} className="flex items-center gap-2">
                <div className="min-w-0 flex-1">
                  <HistoryRow item={item} />
                </div>
                <SearchAgainLink item={item} />
                <button
                  type="button"
                  onClick={() => deleteMutation.mutate(item.id)}
                  disabled={deleteMutation.isPending && deleteMutation.variables === item.id}
                  aria-label={`Delete the search "${item.label}"`}
                  title="Delete this search"
                  className="flex size-10 shrink-0 items-center justify-center rounded-md text-muted transition-colors hover:bg-page hover:text-signal-over disabled:opacity-50"
                >
                  <XIcon className="size-4" />
                </button>
              </li>
            ))}
          </ul>

          {pageCount > 1 ? (
            <nav aria-label="History pages" className="mt-4 flex flex-col items-center gap-3 sm:flex-row sm:justify-center">
              <Button className="w-full sm:w-36" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                Previous
              </Button>
              <p className="text-small text-muted">
                Page {page} of {pageCount}
              </p>
              <Button className="w-full sm:w-36" disabled={page >= pageCount} onClick={() => setPage(page + 1)}>
                Next
              </Button>
            </nav>
          ) : null}
        </section>
      ) : null}
    </PageContainer>
  );
}
