import type { StreamConnection } from "@/lib/scan/useJobStream";
import type { ShopTask } from "@/types/jobs";

function clamp(pct: number): number {
  return Number.isFinite(pct) ? Math.min(Math.max(Math.round(pct), 0), 100) : 0;
}

function shortReason(message: string | null): string {
  if (!message) return "Could not be reached";
  const text = message.trim();
  return text.length > 60 ? `${text.slice(0, 57)}...` : text;
}

/** "Live" while the socket is open, "Updating..." while polling, nothing otherwise. */
export function LiveIndicator({ connection }: { connection: StreamConnection }) {
  if (connection !== "live" && connection !== "polling") return null;
  const live = connection === "live";
  return (
    <span className="inline-flex items-center gap-2 rounded-pill bg-selected px-3 py-1 text-label text-primary">
      <span
        aria-hidden="true"
        className={`size-2 rounded-pill bg-primary ${live ? "motion-safe:animate-pulse" : "opacity-50"}`}
      />
      {live ? "Live" : "Updating…"}
    </span>
  );
}

/** Horizontal bar whose width is the real percentage. */
export function ProgressBar({
  pct,
  label,
  size = "md",
  tone = "primary",
}: {
  pct: number;
  label: string;
  size?: "sm" | "md";
  tone?: "primary" | "muted";
}) {
  const value = clamp(pct);
  return (
    <div
      className={`overflow-hidden rounded-pill bg-selected ${size === "md" ? "h-2" : "h-1.5"}`}
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={value}
    >
      <div
        className={`h-full rounded-pill transition-[width] duration-500 ease-out motion-reduce:transition-none ${
          tone === "primary" ? "bg-primary" : "bg-muted"
        }`}
        style={{ width: `${value}%` }}
      />
    </div>
  );
}

export function OverallProgress({ pct, caption }: { pct: number; caption?: string }) {
  const value = clamp(pct);
  return (
    <div>
      <div className="flex items-center justify-between text-small font-semibold text-ink">
        <span>{caption ?? "Progress"}</span>
        <span>{value}%</span>
      </div>
      <div className="mt-2">
        <ProgressBar pct={value} label="Scan progress" />
      </div>
    </div>
  );
}

function ShopRow({ task }: { task: ShopTask }) {
  const done = task.status === "completed";
  const failed = task.status === "failed";
  const running = task.status === "running";
  const waiting = task.status === "pending";
  const pct = done ? 100 : clamp(task.progress_pct);

  const status = done ? "Done" : running ? "Scanning" : failed ? "Failed" : "Waiting";
  const tone = done || running ? "text-primary" : failed ? "text-ink-secondary" : "text-muted";
  const count = `${task.products_found} ${task.products_found === 1 ? "product" : "products"}`;
  const pages =
    task.pages_planned && task.pages_planned > 0 ? `pages ${task.pages_done ?? 0}/${task.pages_planned}` : null;

  return (
    <li className="rounded-md border border-line px-4 py-3">
      <div className="flex items-center justify-between gap-3">
        <span className="flex min-w-0 items-center gap-3">
          {running ? (
            <span
              aria-hidden="true"
              className="size-4 shrink-0 rounded-pill border-2 border-primary border-t-transparent motion-safe:animate-spin"
            />
          ) : (
            <span
              aria-hidden="true"
              className={`size-2 shrink-0 rounded-pill ${done ? "bg-primary" : failed ? "bg-muted" : "bg-line"}`}
            />
          )}
          <span className="truncate text-body font-semibold text-ink">{task.shop_name?.trim() || "Shop"}</span>
        </span>
        <span className={`shrink-0 text-small font-semibold ${tone}`}>{status}</span>
      </div>
      <div className="mt-3">
        <ProgressBar pct={pct} size="sm" tone={failed ? "muted" : "primary"} label={`${task.shop_name} progress`} />
      </div>
      <div className="mt-2 flex min-h-5 items-center justify-between gap-3 text-small text-muted">
        <span className="min-w-0 truncate">
          {waiting
            ? "Waiting to start"
            : failed
              ? `${count} · ${shortReason(task.error_message)}`
              : done && task.error_message
                ? task.error_message.toLowerCase().includes("disabled")
                  ? `${count} · Catalogue mode; saved products kept`
                  : `${count} · Live read unavailable, saved products kept`
                : `${count} · ${pct} %`}
        </span>
        {pages ? <span className="shrink-0 text-label">{pages}</span> : null}
      </div>
    </li>
  );
}

export function ShopProgressList({ tasks }: { tasks: ShopTask[] }) {
  if (tasks.length === 0) return null;
  return (
    <ul className="flex flex-col gap-2">
      {tasks.map((task) => (
        <ShopRow key={task.id} task={task} />
      ))}
    </ul>
  );
}
