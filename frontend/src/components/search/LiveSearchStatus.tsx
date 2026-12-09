"use client";

import { LiveIndicator, OverallProgress, ShopProgressList } from "@/components/scan/ScanProgress";
import type { JobStream } from "@/lib/scan/useJobStream";
import type { LiveScanRead } from "@/types/search";

const ENDED = new Set(["completed", "partial", "failed"]);

/** A shop's error without the "showing saved products" tail, kept short. */
function shortError(message: string | null): string {
  const text = (message ?? "").replace(/\s*Showing the products already saved\.?$/i, "").trim();
  if (!text) return "could not be read";
  return text.length > 140 ? `${text.slice(0, 137)}...` : text;
}

export function isLiveActive(live: LiveScanRead | null | undefined): boolean {
  if (!live || live.job_id == null) return false;
  if (live.status === "started" || live.status === "running" || live.status === "busy") {
    return !(live.job_status && ENDED.has(live.job_status));
  }
  return false;
}

function Muted({ children }: { children: string }) {
  return <p className="text-small text-muted">{children}</p>;
}

function NotReadLive({ names }: { names: string[] }) {
  if (names.length === 0) return null;
  return (
    <p className="text-small text-muted">
      Not read live: {names.join(", ")}. Their saved products are still shown.
    </p>
  );
}

/**
 * What the live read of this search is doing: progress per shop while it runs,
 * then what it found and which shops could not be read (neutral colours: amber
 * and red are for verdicts).
 */
export function LiveSearchStatus({
  live,
  stream,
  query,
  shopNames,
  active,
}: {
  live: LiveScanRead | null | undefined;
  stream: JobStream;
  query: string;
  /** shop id -> name, to name the shops that were not read live. */
  shopNames: Map<number, string>;
  /** The job is being followed (the stream is on). */
  active: boolean;
}) {
  if (!live) return null;
  const skipped = live.skipped_shop_ids.map((id) => shopNames.get(id) ?? `Shop ${id}`);

  if (live.status === "off") {
    return (
      <div className="flex flex-col gap-1">
        <Muted>{live.reason ?? "Showing the products already found."}</Muted>
      </div>
    );
  }
  if (live.status === "unavailable") {
    return (
      <div className="flex flex-col gap-1">
        <Muted>{live.reason ? `${live.reason} Showing the products already found.` : "Live reading is not available right now. Showing the products already found."}</Muted>
        <NotReadLive names={skipped} />
      </div>
    );
  }

  const jobStatus = stream.job?.status ?? live.job_status ?? (live.status === "finished" ? "completed" : null);
  const ended = jobStatus !== null && ENDED.has(jobStatus);
  const tasks = stream.tasks;
  const failedTasks = tasks.filter((task) => task.status === "failed" || (task.error_message && !/disabled/i.test(task.error_message)));
  const shopCount = tasks.length > 0 ? tasks.length : live.shop_ids.length;

  if (live.job_id == null) {
    return (
      <div className="flex flex-col gap-1">
        <Muted>{live.reason ?? "Fresh results, no live scan needed."}</Muted>
        <NotReadLive names={skipped} />
      </div>
    );
  }

  const running = active && !ended;

  return (
    <section
      aria-label="Live scan"
      aria-live="polite"
      className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-4 sm:p-5"
    >
      {live.status === "busy" && running ? (
        <p className="text-small text-ink-secondary">
          {live.reason ?? "A scan is already running. Following it."}
        </p>
      ) : null}

      {running ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-body font-semibold text-ink">
              Reading {shopCount} {shopCount === 1 ? "shop" : "shops"} for &ldquo;{query}&rdquo;…
            </p>
            <LiveIndicator connection={stream.connection} />
          </div>
          <OverallProgress pct={stream.job?.progress_pct ?? 0} caption="Live scan" />
          <ShopProgressList tasks={tasks} />
        </>
      ) : ended ? (
        <>
          <p className="text-body font-semibold text-ink">
            {jobStatus === "failed"
              ? "The live scan could not read the shops. Showing the products already found."
              : stream.job
                ? `Live scan finished: ${stream.job.total_products} ${stream.job.total_products === 1 ? "product" : "products"} read.`
                : "Live scan finished."}
          </p>
          {failedTasks.length > 0 ? (
            <ul className="flex flex-col gap-1 rounded-md bg-selected px-4 py-3 text-small text-ink-secondary">
              {failedTasks.map((task) => (
                <li key={task.id}>
                  <span className="font-semibold">{task.shop_name?.trim() || "Shop"}</span>: {shortError(task.error_message)}
                </li>
              ))}
            </ul>
          ) : null}
        </>
      ) : (
        <p className="text-small text-muted">Connecting to the live scan…</p>
      )}

      <NotReadLive names={skipped} />
    </section>
  );
}
