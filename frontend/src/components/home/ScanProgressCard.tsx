import Link from "next/link";

import { SECONDARY_LINK } from "@/components/app/PageContainer";
import type { ScrapeJob, ShopTask } from "@/types/jobs";

function shortReason(message: string | null): string {
  if (!message) return "Could not be reached";
  const text = message.trim();
  return text.length > 60 ? `${text.slice(0, 57)}...` : text;
}

function TaskRow({ task }: { task: ShopTask }) {
  let status: string;
  let tone = "text-muted";
  if (task.status === "completed") {
    status = `Done · ${task.products_found} ${task.products_found === 1 ? "product" : "products"}`;
    tone = "text-primary";
  } else if (task.status === "running") {
    status = "Scanning";
    tone = "text-primary";
  } else if (task.status === "failed") {
    status = `Failed · ${shortReason(task.error_message)}`;
    tone = "text-ink-secondary";
  } else {
    status = "Waiting";
  }

  return (
    <li className="flex items-center justify-between gap-3 rounded-md border border-line px-4 py-3">
      <span className="flex min-w-0 items-center gap-3">
        {task.status === "running" ? (
          <span
            aria-hidden="true"
            className="size-4 shrink-0 animate-spin rounded-pill border-2 border-primary border-t-transparent"
          />
        ) : (
          <span
            aria-hidden="true"
            className={`size-2 shrink-0 rounded-pill ${task.status === "completed" ? "bg-primary" : "bg-line"}`}
          />
        )}
        <span className="truncate text-body font-semibold text-ink">{task.shop_name}</span>
      </span>
      <span className={`shrink-0 text-right text-small ${tone}`}>{status}</span>
    </li>
  );
}

/** Dashboard card while the latest scan is pending or running. */
export function ScanProgressCard({ job }: { job: ScrapeJob }) {
  const pct = Math.min(Math.max(job.progress_pct, 0), 100);
  return (
    <section aria-labelledby="scan-progress" className="rounded-lg border border-line bg-surface p-6 shadow-card md:p-8">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="scan-progress" className="font-display text-heading-3 text-ink">
            Scanning your shops
          </h2>
          <p className="mt-1 text-small text-muted">
            You can leave this page, the scan keeps running. Your top picks appear here when it ends.
          </p>
        </div>
        <Link href="/scan" className={`${SECONDARY_LINK} h-10 px-4 text-small`}>
          Open scan
        </Link>
      </div>

      <div className="mt-6 flex items-center justify-between text-small font-semibold text-ink">
        <span>Progress</span>
        <span>{pct}%</span>
      </div>
      <div
        className="mt-2 h-2 overflow-hidden rounded-pill bg-selected"
        role="progressbar"
        aria-label="Scan progress"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct}
      >
        <div
          className="h-full rounded-pill bg-primary transition-all duration-500"
          style={{ width: `${Math.max(pct, 4)}%` }}
        />
      </div>

      {job.shop_tasks.length > 0 ? (
        <ul className="mt-6 flex flex-col gap-2">
          {job.shop_tasks.map((task) => (
            <TaskRow key={task.id} task={task} />
          ))}
        </ul>
      ) : null}
    </section>
  );
}
