"use client";

import Link from "next/link";
import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { PageContainer, PageHeader, PRIMARY_LINK, SECONDARY_LINK } from "@/components/app/PageContainer";
import { clearTokens } from "@/lib/auth/storage";
import { redirectTo } from "@/lib/navigation";
import {
  createFirstScrape,
  getJob,
  listJobs,
  listShops,
  type ShopItem,
} from "@/lib/api/jobs";
import { InlineError } from "@/components/home/Notice";
import { LiveFinds } from "@/components/scan/LiveFinds";
import { LiveIndicator, OverallProgress, ShopProgressList } from "@/components/scan/ScanProgress";
import { useJobStream } from "@/lib/scan/useJobStream";
import type { ScrapeJob, ShopTask } from "@/types/jobs";

const STORAGE_ACTIVE_JOB = "buyright.active_scan_job_id";

export function ScanScreen() {
  const queryClient = useQueryClient();
  const [job, setJob] = useState<ScrapeJob | null>(null);
  const [availableShops, setAvailableShops] = useState<ShopItem[]>([]);
  const [selectedShopIds, setSelectedShopIds] = useState<number[]>([]);
  const [isEditModalOpen, setIsEditModalOpen] = useState(false);
  const [isStarting, setIsStarting] = useState(false);
  const [errorNotice, setErrorNotice] = useState<string | null>(null);
  // The server refuses a first scan until the profile and shopping screens are saved.
  const [setupMissing, setSetupMissing] = useState(false);
  // The shops or the scan progress could not be read; "Try again" bumps loadAttempt.
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loadAttempt, setLoadAttempt] = useState(0);

  // Load available shops for editing
  useEffect(() => {
    let cancelled = false;
    listShops()
      .then((shops) => {
        if (cancelled) return;
        setAvailableShops(shops);
        setSelectedShopIds(shops.filter((s) => s.is_active).map((s) => s.id));
      })
      .catch(() => {
        if (!cancelled) setLoadError("We couldn\u2019t load your shops.");
      });
    return () => {
      cancelled = true;
    };
  }, [loadAttempt]);

  // Poll current job from backend
  const pollJob = useCallback(async (jobId: number) => {
    try {
      const updated = await getJob(jobId);
      setJob(updated);
      if (updated.status === "completed" || updated.status === "partial" || updated.status === "failed") {
        return false;
      }
      return true;
    } catch {
      setLoadError("We couldn\u2019t read the progress of your scan.");
      return false;
    }
  }, []);

  // Trigger or resume scan
  const startOrResumeScan = useCallback(async (customShopIds?: number[]) => {
    setIsStarting(true);
    setErrorNotice(null);
    try {
      const created = await createFirstScrape(customShopIds);
      localStorage.setItem(STORAGE_ACTIVE_JOB, String(created.id));
      await pollJob(created.id);
      // The dashboard (kept mounted) must see the new job.
      void queryClient.invalidateQueries({ queryKey: ["jobs"] });
    } catch (err: unknown) {
      const apiErr = err as { code?: string; message?: string; status?: number };
      if (apiErr?.code === "JOB_ALREADY_RUNNING") {
        const jobs = await listJobs();
        const active = jobs.find((j) => j.status === "running" || j.status === "pending");
        if (active) {
          localStorage.setItem(STORAGE_ACTIVE_JOB, String(active.id));
          setJob(active);
        }
      } else if (apiErr?.code === "SETUP_INCOMPLETE") {
        setSetupMissing(true);
        setErrorNotice(apiErr.message ?? "Finish your setup before scanning.");
      } else if (
        apiErr?.code === "INVALID_TOKEN" ||
        apiErr?.message?.toLowerCase().includes("token") ||
        apiErr?.status === 401
      ) {
        clearTokens();
        redirectTo("/login");
      } else {
        setErrorNotice(apiErr?.message || "Failed to start shop scan.");
      }
    } finally {
      setIsStarting(false);
    }
  }, [pollJob, queryClient]);

  // Initial resume from storage or recent jobs (Progress survives leaving the page)
  useEffect(() => {
    const resume = async () => {
      const storedId = localStorage.getItem(STORAGE_ACTIVE_JOB);
      if (storedId) {
        const idNum = parseInt(storedId, 10);
        try {
          const existing = await getJob(idNum);
          setJob(existing);
          if (existing.status === "running" || existing.status === "pending") {
            return;
          }
        } catch {
          localStorage.removeItem(STORAGE_ACTIVE_JOB);
        }
      }

      // Check if user already has an active or recent job
      try {
        const jobs = await listJobs();
        if (jobs.length > 0) {
          const latest = jobs[0];
          setJob(latest);
          localStorage.setItem(STORAGE_ACTIVE_JOB, String(latest.id));
        } else {
          // If no job exists, start one
          await startOrResumeScan();
        }
      } catch {
        setLoadError("We couldn\u2019t load your scan.");
      }
    };

    resume();
  }, [startOrResumeScan, loadAttempt]);

  // Follow the running scan live; the hook falls back to polling by itself.
  const stream = useJobStream(job && (job.status === "running" || job.status === "pending") ? job.id : null);
  const liveJob = stream.job && stream.job.id === job?.id ? stream.job : job;

  // Derive task states
  const tasks: ShopTask[] = useMemo(() => {
    return liveJob?.shop_tasks || [];
  }, [liveJob]);

  // Fallback visual mock if backend hasn't generated tasks yet
  const fallbackTasks: ShopTask[] = useMemo(() => {
    const activeSelectedShops = availableShops.filter((s) =>
      selectedShopIds.length > 0 ? selectedShopIds.includes(s.id) : true
    );
    if (activeSelectedShops.length > 0) {
      return activeSelectedShops.map((s) => ({
        id: s.id,
        shop_id: s.id,
        shop_name: s.name,
        status: "pending" as const,
        products_found: 0,
        error_message: null,
        started_at: null,
        finished_at: null,
        progress_pct: 0,
      }));
    }
    // No placeholder shops: until the user's shops load, show none.
    return [];
  }, [availableShops, selectedShopIds]);

  const displayTasks = tasks.length > 0 ? tasks : fallbackTasks;
  const totalTasks = displayTasks.length;
  const completedTasks = displayTasks.filter((t) => t.status === "completed").length;
  const failedTasks = displayTasks.filter((t) => t.status === "failed").length;
  const isFinished = liveJob?.status === "completed" || liveJob?.status === "partial" || liveJob?.status === "failed";
  const isPartial = liveJob?.status === "partial" || (isFinished && failedTasks > 0 && completedTasks > 0);
  const progressPct = liveJob ? liveJob.progress_pct : 0;

  // No scan can start until the profile and shopping screens are saved: show only
  // what is missing (not the placeholder shop list below).
  if (setupMissing) {
    return (
      <PageContainer>
        <PageHeader title="Pick your shops first" />
        <section className="w-full max-w-2xl rounded-lg border border-line bg-surface p-6 shadow-card md:p-8">
          <p className="text-body text-muted">
            Choose at least one shop and one category you like. We only scan the shops you
            choose.
          </p>
          <Link href="/onboarding?step=4" className={`${PRIMARY_LINK} mt-6`}>
            Pick your shops and categories
          </Link>
        </section>
      </PageContainer>
    );
  }

  return (
    <PageContainer>
      <PageHeader
        title={isFinished ? (liveJob?.status === "failed" ? "Scan failed" : "Scan finished") : "Scanning your shops"}
        description={
          isFinished
            ? "Your products are ready. Open the dashboard to see your top picks."
            : "This takes about a minute. We\u2019re finding products that fit your budget."
        }
      />
      {loadError ? (
        <div className="w-full max-w-2xl">
          <InlineError
            message={loadError}
            onRetry={() => {
              setLoadError(null);
              setLoadAttempt((n) => n + 1);
            }}
          />
        </div>
      ) : null}
      <div className="w-full max-w-2xl rounded-lg border border-line bg-surface p-6 shadow-card md:p-8">
        {/* Partial or Error Notice */}
        {isPartial && (
          <div className="mb-6 p-3.5 bg-amber-50 border border-amber-200 rounded-md flex items-start gap-3 text-xs text-amber-900">
            <svg className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
            </svg>
            <div>
              <p className="font-semibold">Partial scan completed</p>
              <p className="text-amber-800 text-[11px] mt-0.5">
                Some shops could not be reached, but {liveJob?.total_products ?? 0} products are available, including live results and saved catalog products.
              </p>
            </div>
          </div>
        )}

        {errorNotice && (
          <div className="mb-6 p-3.5 bg-red-50 border border-red-200 rounded-md flex items-start gap-3 text-xs text-red-900">
            <svg className="w-4 h-4 text-red-600 shrink-0 mt-0.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <circle cx="12" cy="12" r="10" strokeWidth={2} />
              <path strokeLinecap="round" strokeWidth={2} d="M12 8v4m0 4h.01" />
            </svg>
            <div className="flex flex-col gap-1">
              <p>{errorNotice}</p>
              {setupMissing ? (
                <Link href="/onboarding?step=4" className="font-semibold underline">
                  Pick your shops and categories
                </Link>
              ) : null}
            </div>
          </div>
        )}

        <div className="mb-6 flex flex-col gap-3">
          <div className="flex items-center justify-between gap-3">
            <p className="text-small font-semibold text-ink">
              {isFinished
                ? `Scanned ${completedTasks} of ${totalTasks} shops`
                : `Scanning ${completedTasks + (displayTasks.some((t) => t.status === "running") ? 1 : 0)} of ${totalTasks} shops`}
            </p>
            <LiveIndicator connection={stream.connection} />
          </div>
          <OverallProgress pct={progressPct} />
        </div>

        <div className="mb-8">
          <ShopProgressList tasks={displayTasks} />
        </div>

        {/* What happens next */}
        <div className="mb-6 pt-5 border-t border-line">
          <p className="text-xs font-bold uppercase tracking-wider text-muted mb-4">
            WHAT HAPPENS NEXT
          </p>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="flex items-center gap-2.5">
              <div className="w-6 h-6 rounded-full bg-primary text-on-primary flex items-center justify-center text-xs shrink-0 font-bold">
                ✓
              </div>
              <span className="text-xs sm:text-sm font-medium text-ink">Read prices and details</span>
            </div>
            <div className="flex items-center gap-2.5">
              <div className="w-6 h-6 rounded-full bg-primary text-on-primary flex items-center justify-center text-xs shrink-0 font-bold">
                2
              </div>
              <span className="text-xs sm:text-sm font-medium text-ink leading-snug">Check against your budget</span>
            </div>
            <div className="flex items-center gap-2.5">
              <div className="w-6 h-6 rounded-full bg-selected text-muted flex items-center justify-center text-xs shrink-0 font-bold">
                3
              </div>
              <span className="text-xs sm:text-sm font-medium text-muted leading-snug">Rank by how well they fit</span>
            </div>
          </div>
        </div>

        {/* Info callout */}
        <div className="mb-8 p-4 bg-selected border border-line rounded-lg flex items-start gap-3">
          <div className="w-5 h-5 rounded-full bg-surface text-primary flex items-center justify-center shrink-0 mt-0.5">
            <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
          </div>
          <p className="text-xs sm:text-sm text-ink-secondary leading-relaxed">
            You can leave this page. We&apos;ll keep scanning and tell you when your first results are ready.
          </p>
        </div>

        {/* Action Buttons */}
        <div className="flex flex-col-reverse gap-3 pt-2 sm:flex-row sm:items-center sm:justify-between">
          <button type="button" onClick={() => setIsEditModalOpen(true)} className={SECONDARY_LINK}>
            Edit my shops
          </button>

          <div className="flex flex-col-reverse gap-3 sm:flex-row">
            {isFinished ? (
              <Link href="/results" className={SECONDARY_LINK}>
                See all results
              </Link>
            ) : null}
            <Link href="/" className={PRIMARY_LINK}>
              Go to dashboard
            </Link>
          </div>
        </div>
      </div>

      <LiveFinds products={stream.products} connection={stream.connection} active={!isFinished} />

      {/* Edit Shops Modal */}
      {isEditModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/40 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-surface rounded-lg shadow-xl p-6 border border-line">
            <h2 className="text-base font-bold text-ink mb-1">Select shops to scan</h2>
            <p className="text-xs text-muted mb-4">
              Choose which shops BuyRight will scan for matching products.
            </p>

            <div className="space-y-2.5 mb-6 max-h-60 overflow-y-auto">
              {availableShops.map((shop) => {
                const isChecked = selectedShopIds.includes(shop.id);
                const displayName = shop.name?.trim() || "Shop";
                return (
                  <label
                    key={shop.id}
                    className="flex items-center justify-between p-3 rounded-md border border-line hover:bg-page cursor-pointer transition-colors"
                  >
                    <div className="flex items-center gap-3">
                      <input
                        type="checkbox"
                        checked={isChecked}
                        onChange={(e) => {
                          if (e.target.checked) {
                            setSelectedShopIds([...selectedShopIds, shop.id]);
                          } else {
                            setSelectedShopIds(selectedShopIds.filter((id) => id !== shop.id));
                          }
                        }}
                        className="w-4 h-4 text-primary rounded border-line focus:ring-blue-500"
                      />
                      <span className="text-xs font-semibold text-ink">{displayName}</span>
                    </div>
                    <span className="text-[11px] text-muted">{shop.base_url.replace(/^https?:\/\//, "")}</span>
                  </label>
                );
              })}
            </div>

            <div className="flex items-center justify-end gap-3">
              <button
                type="button"
                onClick={() => setIsEditModalOpen(false)}
                className="px-4 py-2 text-xs font-semibold text-ink-secondary hover:bg-selected rounded-lg transition-colors cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={isStarting || selectedShopIds.length === 0}
                onClick={async () => {
                  setIsEditModalOpen(false);
                  await startOrResumeScan(selectedShopIds);
                }}
                className="px-5 py-2 text-xs font-semibold bg-primary hover:bg-primary-hover text-on-primary rounded-lg transition-colors cursor-pointer"
              >
                {isStarting ? "Starting..." : "Rescan selected shops"}
              </button>
            </div>
          </div>
        </div>
      )}
    </PageContainer>
  );
}
