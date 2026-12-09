"use client";

import { useEffect, useReducer } from "react";
import { useQueryClient } from "@tanstack/react-query";

import { API_URL } from "@/lib/api/config";
import { getJob } from "@/lib/api/jobs";
import { refreshSession } from "@/lib/auth/refresh";
import { getTokens } from "@/lib/auth/storage";
import { isActiveStatus } from "@/lib/dashboard";
import type { JobStatus, ScrapeJob, ShopTask, ShopTaskStatus } from "@/types/jobs";

export type StreamConnection = "connecting" | "live" | "polling" | "closed";

/** A product the scan just saved (WebSocket "product" message). It has no verdict yet. */
export interface LiveProduct {
  product_id: number;
  task_id: number;
  shop_name: string;
  name: string;
  price: string | null;
  currency: string;
  image_url: string | null;
  category: string | null;
  /** Date.now() when the message arrived. */
  receivedAt: number;
}

export interface JobStream {
  job: ScrapeJob | null;
  tasks: ShopTask[];
  products: LiveProduct[];
  connection: StreamConnection;
  error: string | null;
}

const MAX_PRODUCTS = 50;
const RETRY_DELAYS_MS = [1000, 2000, 4000];
const POLL_MS = 2000;
const AUTH_REJECTED = 4401;
const JOB_NOT_FOUND = 4404;

type ServerMessage =
  | {
      type: "snapshot";
      id: number;
      status: JobStatus;
      total_products: number;
      progress_pct: number;
      started_at: string | null;
      finished_at: string | null;
      shop_tasks: ShopTask[];
    }
  | {
      type: "task";
      task_id: number;
      status: ShopTaskStatus;
      progress_pct: number;
      pages_planned: number;
      pages_done: number;
      products_found: number;
      source?: "live" | "saved";
    }
  | ({ type: "product" } & Omit<LiveProduct, "receivedAt">)
  | { type: "job"; status: JobStatus; progress_pct: number }
  | { type: "done"; status: JobStatus; total_products: number };

interface State extends JobStream {
  jobId: number | null;
}

type Action =
  | { kind: "message"; jobId: number; message: ServerMessage; now: number }
  | { kind: "snapshot"; jobId: number; job: ScrapeJob }
  | { kind: "connection"; jobId: number; connection: StreamConnection; error?: string | null };

const emptyState = (jobId: number | null): State => ({
  jobId,
  job: null,
  tasks: [],
  products: [],
  connection: "connecting",
  error: null,
});

function withJob(state: State, patch: Partial<ScrapeJob>): ScrapeJob | null {
  return state.job ? { ...state.job, ...patch, shop_tasks: state.tasks } : null;
}

function reduce(state: State, action: Action): State {
  // Anything for another job (a stale socket) is ignored; a new job starts clean.
  const base = state.jobId === action.jobId ? state : emptyState(action.jobId);

  if (action.kind === "connection") {
    return { ...base, connection: action.connection, error: action.error ?? base.error };
  }
  if (action.kind === "snapshot") {
    // Keep the page counts the socket gave (the HTTP job has none).
    const tasks = action.job.shop_tasks.map((task) => {
      const before = base.tasks.find((t) => t.id === task.id);
      return before ? { pages_planned: before.pages_planned, pages_done: before.pages_done, ...task } : task;
    });
    return { ...base, job: { ...action.job, shop_tasks: tasks }, tasks, error: null };
  }

  const message = action.message;
  switch (message.type) {
    case "snapshot": {
      const job: ScrapeJob = {
        id: message.id,
        status: message.status,
        total_products: message.total_products,
        progress_pct: message.progress_pct,
        started_at: message.started_at,
        finished_at: message.finished_at,
        shop_tasks: message.shop_tasks,
      };
      return { ...base, job, tasks: message.shop_tasks, connection: "live", error: null };
    }
    case "task": {
      const tasks = base.tasks.map((task) =>
        task.id === message.task_id
          ? {
              ...task,
              status: message.status,
              progress_pct: message.progress_pct,
              pages_planned: message.pages_planned,
              pages_done: message.pages_done,
              products_found: message.products_found,
              source: message.source ?? task.source,
            }
          : task,
      );
      return { ...base, tasks, job: withJob({ ...base, tasks }, {}) };
    }
    case "product": {
      const { type: _type, ...rest } = message;
      void _type;
      const next: LiveProduct = { ...rest, receivedAt: action.now };
      const products = [next, ...base.products.filter((p) => p.product_id !== next.product_id)].slice(
        0,
        MAX_PRODUCTS,
      );
      return { ...base, products };
    }
    case "job":
      return {
        ...base,
        job: withJob(base, { status: message.status, progress_pct: message.progress_pct }),
      };
    case "done":
      return {
        ...base,
        job: withJob(base, {
          status: message.status,
          total_products: message.total_products,
          progress_pct: 100,
        }),
        connection: "closed",
      };
  }
}

/** ws(s)://host/api/v1/jobs/{id}/ws from the API URL (http -> ws, https -> wss). */
function socketUrl(jobId: number): string {
  const base = API_URL || window.location.origin;
  return `${base.replace(/^http/, "ws")}/api/v1/jobs/${jobId}/ws`;
}

function parse(raw: unknown): ServerMessage | null {
  if (typeof raw !== "string") return null;
  try {
    const value: unknown = JSON.parse(raw);
    if (typeof value === "object" && value !== null && "type" in value) return value as ServerMessage;
  } catch {
    // Not JSON: ignore the frame.
  }
  return null;
}

/**
 * Follows a running scan job live. The server pushes progress and each product
 * as it is saved over a WebSocket; if the socket cannot be kept (3 reconnects
 * with 1 s, 2 s, 4 s backoff), the job is polled every 2 s instead.
 *
 * Pass null to do nothing (no job, or a job that already ended). Pages stay
 * mounted when hidden (Activity): React runs the effect cleanup then, so the
 * socket closes while the page is hidden and reopens when it is shown again.
 */
export function useJobStream(jobId: number | null): JobStream {
  const queryClient = useQueryClient();
  const [state, dispatch] = useReducer(reduce, jobId, emptyState);

  useEffect(() => {
    if (jobId === null) return;
    const id = jobId;
    let disposed = false;
    let socket: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let poller: ReturnType<typeof setInterval> | undefined;
    let attempt = 0;
    let refreshed = false;
    let finished = false;

    const set = (connection: StreamConnection, error?: string | null) =>
      dispatch({ kind: "connection", jobId: id, connection, error });

    const finish = () => {
      finished = true;
      void queryClient.invalidateQueries({ queryKey: ["jobs"] });
      void queryClient.invalidateQueries({ queryKey: ["products"] });
      // Final state with each shop's error message (the socket does not send it).
      void getJob(id)
        .then((job) => {
          if (!disposed) dispatch({ kind: "snapshot", jobId: id, job });
        })
        .catch(() => undefined);
    };

    const startPolling = () => {
      if (disposed || poller !== undefined) return;
      set("polling");
      const tick = async () => {
        try {
          const job = await getJob(id);
          if (disposed) return;
          dispatch({ kind: "snapshot", jobId: id, job });
          if (!isActiveStatus(job.status)) {
            clearInterval(poller);
            set("closed");
            finish();
          }
        } catch {
          // Keep trying at the next tick.
        }
      };
      void tick();
      poller = setInterval(() => void tick(), POLL_MS);
    };

    const retryOrPoll = () => {
      if (disposed || finished) return;
      if (attempt >= RETRY_DELAYS_MS.length) {
        startPolling();
        return;
      }
      set("connecting");
      timer = setTimeout(connect, RETRY_DELAYS_MS[attempt]);
      attempt += 1;
    };

    function connect() {
      if (disposed) return;
      let ws: WebSocket;
      try {
        ws = new WebSocket(socketUrl(id));
      } catch {
        retryOrPoll();
        return;
      }
      socket = ws;

      ws.onopen = () => {
        const token = getTokens()?.accessToken;
        ws.send(JSON.stringify({ type: "auth", token: token ?? "" }));
      };
      ws.onmessage = (event) => {
        const message = parse(event.data);
        if (!message || disposed) return;
        if (message.type === "snapshot") {
          attempt = 0;
          refreshed = false;
        }
        dispatch({ kind: "message", jobId: id, message, now: Date.now() });
        if (message.type === "done") finish();
      };
      ws.onclose = (event) => {
        if (disposed || socket !== ws) return;
        socket = null;
        if (finished || event.code === 1000) {
          if (!finished) finish();
          set("closed");
        } else if (event.code === JOB_NOT_FOUND) {
          set("closed", "This scan could not be found.");
        } else if (event.code === AUTH_REJECTED) {
          // One token refresh, then give up.
          if (refreshed) {
            set("closed", "Your session expired. Sign in again.");
            return;
          }
          refreshed = true;
          void refreshSession().then((outcome) => {
            if (disposed) return;
            if (outcome === "refreshed") connect();
            else if (outcome === "unreachable") retryOrPoll();
            else set("closed", "Your session expired. Sign in again.");
          });
        } else {
          retryOrPoll();
        }
      };
      // onerror is always followed by onclose, which handles the retry.
      ws.onerror = () => undefined;
    }

    connect();

    return () => {
      disposed = true;
      clearTimeout(timer);
      clearInterval(poller);
      if (socket) {
        socket.onclose = null;
        socket.onmessage = null;
        socket.close();
      }
    };
  }, [jobId, queryClient]);

  if (jobId === null || state.jobId !== jobId) return emptyStream();
  const { jobId: _jobId, ...stream } = state;
  void _jobId;
  return withLiveTotals(stream);
}

const FINISHED: ReadonlySet<string> = new Set(["completed", "partial", "failed"]);

/**
 * Shops in a stable order (task id), and the job's percentage as the mean of its
 * shops' percentages. The server sends the job's own percentage only when a shop
 * finishes, so a running shop at 80 % would leave the overall bar at 0 %. Same
 * formula as the backend: finished shops count 100.
 */
function withLiveTotals(stream: JobStream): JobStream {
  const tasks = [...stream.tasks].sort((a, b) => a.id - b.id);
  if (!stream.job || tasks.length === 0) return { ...stream, tasks };
  const shopPct = (task: ShopTask) => (FINISHED.has(task.status) ? 100 : Math.max(0, Math.min(99, task.progress_pct ?? 0)));
  const mean = Math.round(tasks.reduce((sum, task) => sum + shopPct(task), 0) / tasks.length);
  const progress_pct = FINISHED.has(stream.job.status) ? 100 : Math.max(stream.job.progress_pct ?? 0, Math.min(99, mean));
  return { ...stream, tasks, job: { ...stream.job, progress_pct, shop_tasks: tasks } };
}

const EMPTY: JobStream = { job: null, tasks: [], products: [], connection: "connecting", error: null };
function emptyStream(): JobStream {
  return EMPTY;
}
