"use client";

import Link from "next/link";
import React, { useCallback, useEffect, useMemo, useState } from "react";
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
import type { ScrapeJob, ShopTask } from "@/types/jobs";

const STORAGE_ACTIVE_JOB = "buyright.active_scan_job_id";

function formatShopName(name: string): string {
  return name?.trim() || "Shop";
}

export function ScanScreen() {
  const [job, setJob] = useState<ScrapeJob | null>(null);
  const [availableShops, setAvailableShops] = useState<ShopItem[]>([]);
  const [selectedShopIds, setSelectedShopIds] = useState<number[]>([]);
  const [isEditModalOpen, setIsEditModalOpen] = useState(false);
  const [isStarting, setIsStarting] = useState(false);
  const [errorNotice, setErrorNotice] = useState<string | null>(null);
  // The server refuses a first scan until the profile and shopping screens are saved.
  const [setupMissing, setSetupMissing] = useState(false);

  // Load available shops for editing
  useEffect(() => {
    listShops().then((shops) => {
      setAvailableShops(shops);
      setSelectedShopIds(shops.filter((s) => s.is_active).map((s) => s.id));
    });
  }, []);

  // Poll current job from backend
  const pollJob = useCallback(async (jobId: number) => {
    try {
      const updated = await getJob(jobId);
      setJob(updated);
      if (updated.status === "completed" || updated.status === "partial" || updated.status === "failed") {
        return false;
      }
      return true;
    } catch (err: unknown) {
      console.error("Error polling scan job:", err);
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
  }, [pollJob]);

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
        // Fallback for unauthenticated preview mode
      }
    };

    resume();
  }, [startOrResumeScan]);

  // Periodic polling while scan is running on the server
  useEffect(() => {
    if (!job) return;
    if (job.status !== "running" && job.status !== "pending") return;

    const interval = setInterval(async () => {
      const shouldContinue = await pollJob(job.id);
      if (!shouldContinue) {
        clearInterval(interval);
      }
    }, 1500);

    return () => clearInterval(interval);
  }, [job, pollJob]);

  // Derive task states
  const tasks: ShopTask[] = useMemo(() => {
    return job?.shop_tasks || [];
  }, [job]);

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
      }));
    }
    return [
      { id: 1, shop_id: 1, shop_name: "Mytek", status: "pending", products_found: 0, error_message: null, started_at: null, finished_at: null },
      { id: 2, shop_id: 2, shop_name: "Tunisianet", status: "pending", products_found: 0, error_message: null, started_at: null, finished_at: null },
      { id: 3, shop_id: 3, shop_name: "Wiki", status: "pending", products_found: 0, error_message: null, started_at: null, finished_at: null },
      { id: 53, shop_id: 53, shop_name: "SpaceNet", status: "pending", products_found: 0, error_message: null, started_at: null, finished_at: null },
      { id: 54, shop_id: 54, shop_name: "Electro Tounes", status: "pending", products_found: 0, error_message: null, started_at: null, finished_at: null },
    ];
  }, [availableShops, selectedShopIds]);

  const displayTasks = tasks.length > 0 ? tasks : fallbackTasks;
  const totalTasks = displayTasks.length;
  const completedTasks = displayTasks.filter((t) => t.status === "completed").length;
  const failedTasks = displayTasks.filter((t) => t.status === "failed").length;
  const isFinished = job?.status === "completed" || job?.status === "partial" || job?.status === "failed";
  const isPartial = job?.status === "partial" || (isFinished && failedTasks > 0 && completedTasks > 0);
  const progressPct = job ? job.progress_pct : 0;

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
        title={isFinished ? (job?.status === "failed" ? "Scan failed" : "Scan finished") : "Scanning your shops"}
        description={
          isFinished
            ? "Your products are ready. Open the dashboard to see your top picks."
            : "This takes about a minute. We\u2019re finding products that fit your budget."
        }
      />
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
                Some shops could not be reached, but {job?.total_products ?? 0} products were successfully retrieved from reachable shops.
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

        {/* Progress Bar & Counter */}
        <div className="mb-6">
          <div className="flex items-center justify-between text-xs font-semibold mb-2">
            <span className="text-ink">
              {isFinished
                ? `Scanned ${completedTasks} of ${totalTasks} shops`
                : `Scanning ${completedTasks + (displayTasks.some((t) => t.status === "running") ? 1 : 0)} of ${totalTasks} shops`}
            </span>
            <span className="text-ink font-bold">{progressPct}%</span>
          </div>
          <div className="w-full h-2 bg-selected rounded-full overflow-hidden">
            <div
              className="h-full bg-primary rounded-full transition-all duration-500 ease-out"
              style={{ width: `${Math.max(progressPct, 4)}%` }}
            />
          </div>
        </div>

        {/* Stack of Shop Tasks (Mytek, Tunisianet, Wiki, ...) */}
        <div className="space-y-3.5 mb-8">
          {displayTasks.map((task, idx) => {
            const formattedName = formatShopName(task.shop_name);

            if (task.status === "completed") {
              return (
                <div
                  key={task.id || idx}
                  className="flex items-center justify-between p-4 sm:p-4.5 rounded-lg border border-line bg-surface transition-all "
                >
                  <div className="flex items-center gap-3.5">
                    <div className="w-7 h-7 rounded-full bg-primary text-on-primary flex items-center justify-center shrink-0">
                      <svg className="w-4 h-4" fill="none" stroke="currentColor" strokeWidth={2.5} viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                      </svg>
                    </div>
                    <div>
                      <p className="text-sm sm:text-base font-bold text-ink">{formattedName}</p>
                      <p className="text-xs text-muted mt-0.5">{task.products_found} products found</p>
                      {task.error_message ? (
                        <p className="text-xs text-amber-700 mt-0.5" title={task.error_message}>
                          Live read unavailable, showing the products already saved.
                        </p>
                      ) : null}
                    </div>
                  </div>
                  <span className="text-xs sm:text-sm font-semibold text-primary">Done</span>
                </div>
              );
            }

            if (task.status === "running") {
              return (
                <div
                  key={task.id || idx}
                  className="flex items-center justify-between p-4 sm:p-4.5 rounded-lg border-2 border-primary bg-surface shadow-xs transition-all"
                >
                  <div className="flex items-center gap-3.5">
                    <div className="w-7 h-7 rounded-full border-2 border-primary border-t-transparent animate-spin shrink-0" />
                    <div>
                      <p className="text-sm sm:text-base font-bold text-ink">{formattedName}</p>
                      <p className="text-xs text-primary mt-0.5">
                        {task.products_found > 0
                          ? `Reading prices... ${task.products_found} found so far`
                          : "Reading prices... scanning catalog"}
                      </p>
                    </div>
                  </div>
                  <span className="text-xs sm:text-sm font-semibold text-primary">Scanning</span>
                </div>
              );
            }

            if (task.status === "failed") {
              return (
                <div
                  key={task.id || idx}
                  className="flex items-center justify-between p-4 sm:p-4.5 rounded-lg border border-red-200 bg-red-50/20 transition-all"
                >
                  <div className="flex items-center gap-3.5">
                    <div className="w-7 h-7 rounded-full bg-red-100 text-red-600 flex items-center justify-center shrink-0">
                      <svg className="w-4 h-4" fill="none" stroke="currentColor" strokeWidth={2.5} viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
                      </svg>
                    </div>
                    <div>
                      <p className="text-sm sm:text-base font-bold text-ink">{formattedName}</p>
                      <p className="text-xs text-red-600 mt-0.5">{task.error_message || "Connection failed"}</p>
                    </div>
                  </div>
                  <span className="text-xs sm:text-sm font-semibold text-red-600">Failed</span>
                </div>
              );
            }

            // Pending state (matches mockup)
            return (
              <div
                key={task.id || idx}
                className="flex items-center justify-between p-4 sm:p-4.5 rounded-lg border border-line bg-surface transition-all "
              >
                <div className="flex items-center gap-3.5">
                  <div className="w-7 h-7 rounded-full border border-dashed border-line flex items-center justify-center shrink-0" />
                  <div>
                    <p className="text-sm sm:text-base font-bold text-ink">{formattedName}</p>
                    <p className="text-xs sm:text-sm text-muted mt-0.5">Waiting to start</p>
                  </div>
                </div>
                <span className="text-xs sm:text-sm font-medium text-muted">Next</span>
              </div>
            );
          })}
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
                const displayName = formatShopName(shop.name);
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
