"""Live progress of scan jobs: an in-process event hub and the progress maths.

The scan runner (a FastAPI background task, so a worker thread) publishes what
it does; each WebSocket client of a job (``GET /jobs/{id}/ws``) subscribes and
gets the events on the event loop it runs in.

Limit: the hub lives in the memory of ONE API process. A client connected to
another worker than the one running the scan sees no live events (the WebSocket
then falls back to polling the database). Several workers would need Redis
pub/sub (or similar) behind ``publish``/``subscribe``.

Thread safety: every method of ``ScanEventHub`` may be called from any thread.
Subscribers are ``asyncio.Queue``s fed with ``loop.call_soon_threadsafe``. The
queues are bounded: when a client is slow the oldest queued event is dropped,
and the final ``done`` event is never dropped (nothing is published after it).
"""

import asyncio
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("app.scan_events")

QUEUE_SIZE = 256
#: A task event (progress numbers only) is sent at most this often per task.
TASK_EVENT_INTERVAL = 0.25

_FINISHED = ("completed", "failed")


def task_progress_pct(
    status: str,
    planned: int,
    done: int,
    elapsed: float,
    time_budget: float | None,
) -> int:
    """Percentage of a shop: 0 before it starts, 100 when it ended, else real numbers.

    While running: the larger of pages done / pages planned and elapsed / time
    budget (the budget can end the read before every planned page), at most 99.
    """
    if status in _FINISHED:
        return 100
    if status != "running":
        return 0
    by_pages = done / planned if planned > 0 else 0.0
    by_time = elapsed / time_budget if time_budget and time_budget > 0 else 0.0
    return int(min(99, max(by_pages, by_time) * 100))


@dataclass
class TaskState:
    task_id: int
    shop_id: int
    shop_name: str
    status: str = "pending"
    planned: int = 0
    done: int = 0
    products_found: int = 0
    source: str = "live"
    time_budget: float | None = None
    started: float | None = None
    last_sent: float = 0.0

    def pct(self) -> int:
        elapsed = time.monotonic() - self.started if self.started is not None else 0.0
        return task_progress_pct(self.status, self.planned, self.done, elapsed, self.time_budget)

    def event(self) -> dict[str, Any]:
        return {
            "type": "task",
            "task_id": self.task_id,
            "shop_id": self.shop_id,
            "shop_name": self.shop_name,
            "status": self.status,
            "progress_pct": self.pct(),
            "pages_planned": self.planned,
            "pages_done": self.done,
            "products_found": self.products_found,
            "source": self.source,
        }


@dataclass
class _JobState:
    tasks: dict[int, TaskState] = field(default_factory=dict)

    def pct(self) -> int:
        if not self.tasks:
            return 0
        return int(sum(t.pct() for t in self.tasks.values()) / len(self.tasks))


class Subscription:
    """One client's stream of events for a job. Create it inside the event loop."""

    def __init__(self, hub: "ScanEventHub", job_id: int, maxsize: int = QUEUE_SIZE) -> None:
        self._hub = hub
        self.job_id = job_id
        self._loop = asyncio.get_running_loop()
        self.queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=maxsize)

    def _put(self, event: dict[str, Any]) -> None:  # runs in the loop
        while self.queue.full():
            self.queue.get_nowait()  # drop the oldest
        self.queue.put_nowait(event)

    def deliver(self, event: dict[str, Any]) -> bool:
        """Thread-safe. False when the client's loop is gone."""
        try:
            self._loop.call_soon_threadsafe(self._put, event)
        except RuntimeError:
            return False
        return True

    async def get(self, timeout: float | None = None) -> dict[str, Any] | None:
        """Next event, or None after ``timeout`` seconds without one."""
        try:
            return await asyncio.wait_for(self.queue.get(), timeout)
        except TimeoutError:
            return None

    def close(self) -> None:
        self._hub._unsubscribe(self)


class ScanEventHub:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subs: dict[int, list[Subscription]] = {}
        self._jobs: dict[int, _JobState] = {}

    # --- subscribers -------------------------------------------------------

    def subscribe(self, job_id: int, maxsize: int = QUEUE_SIZE) -> Subscription:
        sub = Subscription(self, job_id, maxsize)
        with self._lock:
            self._subs.setdefault(job_id, []).append(sub)
        return sub

    def _unsubscribe(self, sub: Subscription) -> None:
        with self._lock:
            subs = self._subs.get(sub.job_id, [])
            if sub in subs:
                subs.remove(sub)
            if not subs:
                self._subs.pop(sub.job_id, None)

    def publish(self, job_id: int, event: dict[str, Any]) -> None:
        with self._lock:
            subs = list(self._subs.get(job_id, ()))
        for sub in subs:
            if not sub.deliver(event):
                self._unsubscribe(sub)

    # --- progress state (what the runner reports) ----------------------------

    def begin_job(self, job_id: int, tasks: list[tuple[int, int, str, str]]) -> None:
        """tasks: (task_id, shop_id, shop_name, status) of every task of the job."""
        with self._lock:
            self._jobs[job_id] = _JobState(
                {t[0]: TaskState(t[0], t[1], t[2], str(t[3])) for t in tasks}
            )

    def _task(self, job_id: int, task_id: int) -> TaskState | None:
        job = self._jobs.get(job_id)
        return job.tasks.get(task_id) if job else None

    def _emit_task(self, job_id: int, task_id: int, *, force: bool) -> None:
        with self._lock:
            task = self._task(job_id, task_id)
            if task is None:
                return
            now = time.monotonic()
            if not force and now - task.last_sent < TASK_EVENT_INTERVAL:
                return
            task.last_sent = now
            event = task.event()
        self.publish(job_id, event)

    def task_started(self, job_id: int, task_id: int, time_budget: float | None) -> None:
        with self._lock:
            task = self._task(job_id, task_id)
            if task is None:
                return
            task.status, task.started, task.time_budget = "running", time.monotonic(), time_budget
        self._emit_task(job_id, task_id, force=True)

    def task_plan(self, job_id: int, task_id: int, planned: int) -> None:
        with self._lock:
            task = self._task(job_id, task_id)
            if task is None:
                return
            task.planned = planned
        self._emit_task(job_id, task_id, force=True)

    def task_page(self, job_id: int, task_id: int, products_found: int | None = None) -> None:
        """One planned page was read (a product or a skipped page)."""
        with self._lock:
            task = self._task(job_id, task_id)
            if task is None:
                return
            task.done += 1
            if products_found is not None:
                task.products_found = products_found
        self._emit_task(job_id, task_id, force=False)

    def task_finished(
        self, job_id: int, task_id: int, status: str, products_found: int, source: str = "live"
    ) -> None:
        with self._lock:
            task = self._task(job_id, task_id)
            if task is None:
                return
            task.status, task.products_found = str(status), products_found
            task.source = source
        self._emit_task(job_id, task_id, force=True)

    def publish_job(self, job_id: int, status: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            pct = job.pct() if job else 0
        self.publish(job_id, {"type": "job", "status": str(status), "progress_pct": pct})

    def finish_job(self, job_id: int, status: str, total_products: int) -> None:
        """The last event of a job: ``done``. Forgets the job's progress."""
        self.publish(
            job_id, {"type": "done", "status": str(status), "total_products": total_products}
        )
        with self._lock:
            self._jobs.pop(job_id, None)

    def forget_job(self, job_id: int) -> None:
        with self._lock:
            self._jobs.pop(job_id, None)

    def progress(self, job_id: int) -> dict[str, Any] | None:
        """Live numbers of a job running in this process, else None."""
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            return {
                "progress_pct": job.pct(),
                "tasks": {tid: t.event() for tid, t in job.tasks.items()},
            }


hub = ScanEventHub()
