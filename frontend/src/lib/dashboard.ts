import type { JobStatus, ScrapeJob } from "@/types/jobs";

/** Query keys of the scan jobs. Products use productQueryKeys (lib/api/products). */
export const JOBS_KEY = ["jobs", "list"] as const;
export const jobKey = (id: number) => ["jobs", "detail", id] as const;

export const isActiveStatus = (status: JobStatus) => status === "pending" || status === "running";
export const isFinishedStatus = (status: JobStatus) => !isActiveStatus(status);

/** Shops that could not be read in a job, by name. */
export function failedShopNames(job: ScrapeJob): string[] {
  return job.shop_tasks.filter((task) => task.status === "failed").map((task) => task.shop_name);
}

export function formatDt(value: string | number): string {
  const amount = Number(value);
  if (!Number.isFinite(amount)) return String(value);
  return `${amount.toLocaleString("fr-TN", { maximumFractionDigits: 3 })} DT`;
}
