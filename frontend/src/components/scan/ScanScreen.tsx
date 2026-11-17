"use client";

import Link from "next/link";
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { clearTokens } from "@/lib/auth/storage";
import { redirectTo } from "@/lib/navigation";
import {
  createFirstScrape,
  getJob,
  listJobs,
  listShops,
  simulateJob,
  type ShopItem,
} from "@/lib/api/jobs";
import type { ScrapeJob, ShopTask } from "@/types/jobs";

const STORAGE_ACTIVE_JOB = "buyright.active_scan_job_id";

function formatShopName(name: string): string {
  return name?.trim() || "Shop";
}

export function ScanScreen() {
  const router = useRouter();
  const [job, setJob] = useState<ScrapeJob | null>(null);
  const [availableShops, setAvailableShops] = useState<ShopItem[]>([]);
  const [selectedShopIds, setSelectedShopIds] = useState<number[]>([]);
  const [isEditModalOpen, setIsEditModalOpen] = useState(false);
  const [isStarting, setIsStarting] = useState(false);
  const [isSimulating, setIsSimulating] = useState(false);
  const [errorNotice, setErrorNotice] = useState<string | null>(null);
  // The server refuses a first scan until the profile and shopping screens are saved.
  const [setupMissing, setSetupMissing] = useState(false);

  const simulationTimerRef = useRef<NodeJS.Timeout | null>(null);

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
    if (!job || isSimulating) return;
    if (job.status !== "running" && job.status !== "pending") return;

    const interval = setInterval(async () => {
      const shouldContinue = await pollJob(job.id);
      if (!shouldContinue) {
        clearInterval(interval);
      }
    }, 1500);

    return () => clearInterval(interval);
  }, [job, pollJob, isSimulating]);

  // Clean up timer on unmount
  useEffect(() => {
    return () => {
      if (simulationTimerRef.current) clearTimeout(simulationTimerRef.current);
    };
  }, []);

  // --- LIVE FAKE TEST SIMULATION ---
  const runFakeScanSimulation = useCallback(async () => {
    setIsSimulating(true);
    setErrorNotice(null);

    // If a backend job exists, also trigger backend simulation
    if (job?.id) {
      simulateJob(job.id).catch(() => {});
    }

    const activeSelectedShops = availableShops.filter((s) =>
      selectedShopIds.length > 0 ? selectedShopIds.includes(s.id) : true
    );
    const initialTasks: ShopTask[] =
      activeSelectedShops.length > 0
        ? activeSelectedShops.map((s) => ({
            id: s.id,
            shop_id: s.id,
            shop_name: s.name,
            status: "pending" as const,
            products_found: 0,
            error_message: null,
            started_at: null,
            finished_at: null,
          }))
        : [
            { id: 1, shop_id: 1, shop_name: "Mytek", status: "pending", products_found: 0, error_message: null, started_at: null, finished_at: null },
            { id: 2, shop_id: 2, shop_name: "Tunisianet", status: "pending", products_found: 0, error_message: null, started_at: null, finished_at: null },
            { id: 3, shop_id: 3, shop_name: "Wiki", status: "pending", products_found: 0, error_message: null, started_at: null, finished_at: null },
            { id: 53, shop_id: 53, shop_name: "SpaceNet", status: "pending", products_found: 0, error_message: null, started_at: null, finished_at: null },
            { id: 54, shop_id: 54, shop_name: "Electro Tounes", status: "pending", products_found: 0, error_message: null, started_at: null, finished_at: null },
          ];

    const sampleCounts = [214, 96, 150, 180, 115, 230];
    const productCounts = initialTasks.map((_, idx) => sampleCounts[idx % sampleCounts.length]);

    // Reset to initial 0% state exactly like the design mockup
    setJob({
      id: job?.id || 999,
      status: "running",
      total_products: 0,
      progress_pct: 0,
      started_at: new Date().toISOString(),
      finished_at: null,
      shop_tasks: initialTasks,
    });

    const sleep = (ms: number) => new Promise((resolve) => {
      simulationTimerRef.current = setTimeout(resolve, ms);
    });

    let accumulatedProducts = 0;
    const currentTasks = [...initialTasks];

    for (let i = 0; i < currentTasks.length; i++) {
      // 1. Set current shop to Scanning
      currentTasks[i] = {
        ...currentTasks[i],
        status: "running",
        products_found: Math.floor(productCounts[i] / 2),
      };
      setJob((prev) => ({
        id: prev?.id || 999,
        status: "running",
        total_products: accumulatedProducts,
        progress_pct: Math.floor((i / currentTasks.length) * 100),
        started_at: prev?.started_at || null,
        finished_at: null,
        shop_tasks: [...currentTasks],
      }));

      await sleep(1800);

      // 2. Complete current shop
      const count = productCounts[i];
      accumulatedProducts += count;
      currentTasks[i] = {
        ...currentTasks[i],
        status: "completed",
        products_found: count,
        finished_at: new Date().toISOString(),
      };
      const pct = Math.floor(((i + 1) / currentTasks.length) * 100);

      setJob({
        id: job?.id || 999,
        status: i === currentTasks.length - 1 ? "completed" : "running",
        total_products: accumulatedProducts,
        progress_pct: pct,
        started_at: new Date().toISOString(),
        finished_at: i === currentTasks.length - 1 ? new Date().toISOString() : null,
        shop_tasks: [...currentTasks],
      });

      await sleep(1000);
    }

    setIsSimulating(false);
  }, [job, availableShops, selectedShopIds]);

  // Calculations for UI
  const tasks: ShopTask[] = job?.shop_tasks || [];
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
      <div className="flex flex-1 items-start justify-center px-4 py-8 md:px-12 md:py-16">
        <section className="w-full max-w-xl rounded-lg border border-line bg-surface p-6 shadow-card md:p-8">
          <h1 className="font-display text-heading-2 text-ink">Pick your shops first</h1>
          <p className="mt-2 text-body text-muted">
            Choose at least one shop and one category you like. We only scan the shops you
            choose.
          </p>
          <Link
            href="/onboarding?step=4"
            className="mt-6 inline-flex h-12 items-center justify-center rounded-md bg-primary px-6 text-body font-semibold text-on-primary hover:bg-primary-hover"
          >
            Pick your shops and categories
          </Link>
        </section>
      </div>
    );
  }

  return (
    <div className="flex-1 w-full bg-[#f8fafc] flex flex-col items-center justify-center p-6 md:p-10 overflow-y-auto">
      <div className="w-full max-w-[620px] bg-white rounded-2xl border border-slate-200/80 shadow-xs p-8 md:p-10">
        {/* Card Header with Quick Test Button */}
        <div className="flex items-start justify-between gap-4 mb-6">
          <div>
            <h1 className="font-display text-2xl font-bold text-slate-900 tracking-tight">
              Scanning your shops
            </h1>
            <p className="text-xs text-slate-500 mt-1">
              This takes about a minute. We&apos;re finding products that fit your budget.
            </p>
          </div>

          <button
            type="button"
            onClick={runFakeScanSimulation}
            disabled={isSimulating}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-blue-200 bg-blue-50/80 hover:bg-blue-100/80 text-blue-800 text-[11px] font-semibold transition-all shrink-0 cursor-pointer shadow-2xs"
            title="Simulate scanning Shop 1, then Shop 2, Shop 3, Shop 4"
          >
            <svg
              className={`w-3.5 h-3.5 text-blue-700 ${isSimulating ? "animate-spin" : ""}`}
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M14.752 11.168l-3.197-2.132A1 1 0 0010 9.87v4.263a1 1 0 001.555.832l3.197-2.132a1 1 0 000-1.664z" />
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
            {isSimulating ? "Testing..." : "Run fake test"}
          </button>
        </div>

        {/* Partial or Error Notice */}
        {isPartial && (
          <div className="mb-6 p-3.5 bg-amber-50 border border-amber-200 rounded-xl flex items-start gap-3 text-xs text-amber-900">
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
          <div className="mb-6 p-3.5 bg-red-50 border border-red-200 rounded-xl flex items-start gap-3 text-xs text-red-900">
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
            <span className="text-slate-800">
              {isFinished
                ? `Scanned ${completedTasks} of ${totalTasks} shops`
                : `Scanning ${completedTasks + (displayTasks.some((t) => t.status === "running") ? 1 : 0)} of ${totalTasks} shops`}
            </span>
            <span className="text-slate-900 font-bold">{progressPct}%</span>
          </div>
          <div className="w-full h-2 bg-slate-100 rounded-full overflow-hidden">
            <div
              className="h-full bg-[#0b1849] rounded-full transition-all duration-500 ease-out"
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
                  className="flex items-center justify-between p-4 sm:p-4.5 rounded-2xl border border-slate-200/90 bg-white transition-all shadow-2xs"
                >
                  <div className="flex items-center gap-3.5">
                    <div className="w-7 h-7 rounded-full bg-[#0E7A53] text-white flex items-center justify-center shrink-0">
                      <svg className="w-4 h-4" fill="none" stroke="currentColor" strokeWidth={2.5} viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                      </svg>
                    </div>
                    <div>
                      <p className="text-sm sm:text-base font-bold text-slate-900">{formattedName}</p>
                      <p className="text-xs text-slate-500 mt-0.5">{task.products_found} products found</p>
                      {task.error_message ? (
                        <p className="text-xs text-amber-700 mt-0.5" title={task.error_message}>
                          Live read unavailable, showing the products already saved.
                        </p>
                      ) : null}
                    </div>
                  </div>
                  <span className="text-xs sm:text-sm font-semibold text-[#0E7A53]">Done</span>
                </div>
              );
            }

            if (task.status === "running") {
              return (
                <div
                  key={task.id || idx}
                  className="flex items-center justify-between p-4 sm:p-4.5 rounded-2xl border-2 border-blue-600 bg-white shadow-xs transition-all"
                >
                  <div className="flex items-center gap-3.5">
                    <div className="w-7 h-7 rounded-full border-2 border-blue-600 border-t-transparent animate-spin shrink-0" />
                    <div>
                      <p className="text-sm sm:text-base font-bold text-slate-900">{formattedName}</p>
                      <p className="text-xs text-blue-600 mt-0.5">
                        {task.products_found > 0
                          ? `Reading prices... ${task.products_found} found so far`
                          : "Reading prices... scanning catalog"}
                      </p>
                    </div>
                  </div>
                  <span className="text-xs sm:text-sm font-semibold text-blue-600">Scanning</span>
                </div>
              );
            }

            if (task.status === "failed") {
              return (
                <div
                  key={task.id || idx}
                  className="flex items-center justify-between p-4 sm:p-4.5 rounded-2xl border border-red-200 bg-red-50/20 transition-all"
                >
                  <div className="flex items-center gap-3.5">
                    <div className="w-7 h-7 rounded-full bg-red-100 text-red-600 flex items-center justify-center shrink-0">
                      <svg className="w-4 h-4" fill="none" stroke="currentColor" strokeWidth={2.5} viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
                      </svg>
                    </div>
                    <div>
                      <p className="text-sm sm:text-base font-bold text-slate-900">{formattedName}</p>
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
                className="flex items-center justify-between p-4 sm:p-4.5 rounded-2xl border border-slate-200/90 bg-white transition-all shadow-2xs"
              >
                <div className="flex items-center gap-3.5">
                  <div className="w-7 h-7 rounded-full border border-dashed border-slate-300 flex items-center justify-center shrink-0" />
                  <div>
                    <p className="text-sm sm:text-base font-bold text-slate-800">{formattedName}</p>
                    <p className="text-xs sm:text-sm text-slate-400 mt-0.5">Waiting to start</p>
                  </div>
                </div>
                <span className="text-xs sm:text-sm font-medium text-slate-400">Next</span>
              </div>
            );
          })}
        </div>

        {/* What happens next */}
        <div className="mb-6 pt-5 border-t border-slate-100">
          <p className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-4">
            WHAT HAPPENS NEXT
          </p>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="flex items-center gap-2.5">
              <div className="w-6 h-6 rounded-full bg-[#0E7A53] text-white flex items-center justify-center text-xs shrink-0 font-bold">
                ✓
              </div>
              <span className="text-xs sm:text-sm font-medium text-slate-800">Read prices and details</span>
            </div>
            <div className="flex items-center gap-2.5">
              <div className="w-6 h-6 rounded-full bg-[#0b1849] text-white flex items-center justify-center text-xs shrink-0 font-bold">
                2
              </div>
              <span className="text-xs sm:text-sm font-medium text-slate-800 leading-snug">Check against your budget</span>
            </div>
            <div className="flex items-center gap-2.5">
              <div className="w-6 h-6 rounded-full bg-slate-200 text-slate-500 flex items-center justify-center text-xs shrink-0 font-bold">
                3
              </div>
              <span className="text-xs sm:text-sm font-medium text-slate-400 leading-snug">Rank by how well they fit</span>
            </div>
          </div>
        </div>

        {/* Info callout */}
        <div className="mb-8 p-4 bg-[#F0F6FF] border border-blue-100/90 rounded-2xl flex items-start gap-3">
          <div className="w-5 h-5 rounded-full bg-blue-100 text-blue-700 flex items-center justify-center shrink-0 mt-0.5">
            <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
            </svg>
          </div>
          <p className="text-xs sm:text-sm text-blue-900 leading-relaxed">
            You can leave this page. We&apos;ll keep scanning and tell you when your first results are ready.
          </p>
        </div>

        {/* Action Buttons */}
        <div className="flex items-center justify-between gap-4 pt-2">
          <button
            type="button"
            onClick={() => setIsEditModalOpen(true)}
            className="px-6 py-2.5 rounded-xl border border-slate-300 hover:bg-slate-50 text-slate-700 text-xs sm:text-sm font-semibold transition-colors cursor-pointer"
          >
            Edit my shops
          </button>

          <button
            type="button"
            disabled={!isFinished && (job?.total_products || 0) === 0}
            onClick={() => {
              router.push("/search");
            }}
            className={`px-7 py-2.5 rounded-xl text-xs sm:text-sm font-semibold transition-all ${
              isFinished || (job?.total_products || 0) > 0
                ? "bg-[#0b1849] hover:bg-[#12246b] text-white shadow-xs cursor-pointer"
                : "bg-[#8A9BAE] text-white cursor-not-allowed"
            }`}
          >
            See my results
          </button>
        </div>
      </div>

      {/* Edit Shops Modal */}
      {isEditModalOpen && (
        <div className="fixed inset-0 z-50 bg-black/40 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-white rounded-2xl shadow-xl p-6 border border-slate-200">
            <h2 className="text-base font-bold text-slate-900 mb-1">Select shops to scan</h2>
            <p className="text-xs text-slate-500 mb-4">
              Choose which shops BuyRight will scan for matching products.
            </p>

            <div className="space-y-2.5 mb-6 max-h-60 overflow-y-auto">
              {availableShops.map((shop) => {
                const isChecked = selectedShopIds.includes(shop.id);
                const displayName = formatShopName(shop.name);
                return (
                  <label
                    key={shop.id}
                    className="flex items-center justify-between p-3 rounded-xl border border-slate-200 hover:bg-slate-50 cursor-pointer transition-colors"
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
                        className="w-4 h-4 text-blue-600 rounded border-slate-300 focus:ring-blue-500"
                      />
                      <span className="text-xs font-semibold text-slate-900">{displayName}</span>
                    </div>
                    <span className="text-[11px] text-slate-400">{shop.base_url.replace(/^https?:\/\//, "")}</span>
                  </label>
                );
              })}
            </div>

            <div className="flex items-center justify-end gap-3">
              <button
                type="button"
                onClick={() => setIsEditModalOpen(false)}
                className="px-4 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-100 rounded-lg transition-colors cursor-pointer"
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
                className="px-5 py-2 text-xs font-semibold bg-[#0b1849] hover:bg-blue-950 text-white rounded-lg transition-colors cursor-pointer"
              >
                {isStarting ? "Starting..." : "Rescan selected shops"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
