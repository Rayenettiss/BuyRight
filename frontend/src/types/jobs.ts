export type JobStatus = "pending" | "running" | "completed" | "partial" | "failed";
export type ShopTaskStatus = "pending" | "running" | "completed" | "failed";

export interface ShopTask {
  id: number;
  shop_id: number;
  shop_name: string;
  status: ShopTaskStatus;
  products_found: number;
  error_message: string | null;
  /** "saved": not read live (failed or off); its saved products are used. */
  source?: "live" | "saved";
  started_at: string | null;
  finished_at: string | null;
  /** Real progress of this shop, 0 to 100. */
  progress_pct: number;
  /** Only sent over the WebSocket. */
  pages_planned?: number;
  pages_done?: number;
}

export interface ScrapeJob {
  id: number;
  status: JobStatus;
  total_products: number;
  progress_pct: number;
  started_at: string | null;
  finished_at: string | null;
  shop_tasks: ShopTask[];
}

export interface ScrapeJobCreated {
  id: number;
  status: JobStatus;
  shop_count: number;
}

export interface FinancialSummary {
  available: string | number;
  monthly_remainder?: string | number;
  wallet_balance?: string | number;
}

export interface UserProfile {
  id: number;
  email: string;
  full_name?: string | null;
  status?: string | null;
}
