"""The scan event hub (thread-safe publish, async subscribe) and the progress maths."""

import asyncio
import threading

import pytest

from app.services.scan_events import ScanEventHub, task_progress_pct


@pytest.mark.parametrize(
    ("status", "planned", "done", "elapsed", "budget", "expected"),
    [
        ("pending", 10, 0, 0.0, 60.0, 0),
        ("running", 0, 0, 0.0, 60.0, 0),  # nothing planned yet
        ("running", 10, 0, 0.0, 60.0, 0),
        ("running", 10, 5, 3.0, 60.0, 50),  # pages lead
        ("running", 10, 2, 30.0, 60.0, 50),  # the clock leads
        ("running", 10, 10, 1.0, 60.0, 99),  # never 100 while running
        ("running", 10, 3, 600.0, 60.0, 99),  # over the budget
        ("running", 10, 5, 10.0, None, 50),  # no budget: pages only
        ("running", 0, 0, 15.0, 60.0, 25),  # no plan: the clock alone
        ("completed", 10, 3, 1.0, 60.0, 100),
        ("failed", 0, 0, 0.0, None, 100),
    ],
)
def test_task_progress_pct(status, planned, done, elapsed, budget, expected):
    assert task_progress_pct(status, planned, done, elapsed, budget) == expected


def test_events_published_from_a_thread_reach_the_async_subscriber_in_order():
    async def main():
        hub = ScanEventHub()
        sub = hub.subscribe(1)
        other = hub.subscribe(2)
        worker = threading.Thread(
            target=lambda: [hub.publish(1, {"type": "x", "n": n}) for n in range(5)]
        )
        worker.start()
        worker.join()
        got = [await sub.get(1) for _ in range(5)]
        assert [e["n"] for e in got] == [0, 1, 2, 3, 4]
        assert await other.get(0.05) is None  # another job hears nothing
        sub.close()
        hub.publish(1, {"type": "x", "n": 9})
        assert await sub.get(0.05) is None

    asyncio.run(main())


def test_a_slow_consumer_loses_the_oldest_events_but_never_done():
    async def main():
        hub = ScanEventHub()
        sub = hub.subscribe(1, maxsize=3)

        def burst():
            for n in range(10):
                hub.publish(1, {"type": "task", "n": n})
            hub.publish(1, {"type": "done", "status": "completed", "total_products": 0})

        worker = threading.Thread(target=burst)
        worker.start()
        worker.join()
        await asyncio.sleep(0.05)
        got = []
        while (event := await sub.get(0.05)) is not None:
            got.append(event)
        assert len(got) == 3
        assert got[-1]["type"] == "done"
        assert [e["n"] for e in got[:-1]] == [8, 9]  # the newest progress is kept

    asyncio.run(main())


def test_a_subscriber_whose_loop_is_gone_is_dropped_without_error():
    hub = ScanEventHub()

    async def subscribe():
        return hub.subscribe(1)

    sub = asyncio.run(subscribe())  # the loop closes when this returns
    hub.publish(1, {"type": "job"})
    assert sub not in hub._subs.get(1, [])


def test_progress_of_a_running_job_and_its_mean():
    hub = ScanEventHub()
    hub.begin_job(7, [(1, 10, "A", "pending"), (2, 11, "B", "pending")])
    assert hub.progress(7)["progress_pct"] == 0
    hub.task_started(7, 1, None)
    hub.task_plan(7, 1, 4)
    hub.task_page(7, 1)
    hub.task_page(7, 1, products_found=1)
    live = hub.progress(7)
    assert live["tasks"][1]["progress_pct"] == 50
    assert live["tasks"][1]["pages_planned"] == 4 and live["tasks"][1]["pages_done"] == 2
    assert live["progress_pct"] == 25  # mean of 50 and 0
    hub.task_finished(7, 1, "completed", 1)
    hub.task_finished(7, 2, "failed", 0)
    assert hub.progress(7)["progress_pct"] == 100
    hub.finish_job(7, "partial", 1)
    assert hub.progress(7) is None


def test_task_events_are_throttled_but_status_changes_always_go_out():
    async def main():
        hub = ScanEventHub()
        hub.begin_job(1, [(1, 10, "A", "pending")])
        sub = hub.subscribe(1)
        hub.task_started(1, 1, 60.0)
        hub.task_plan(1, 1, 500)
        for _ in range(400):
            hub.task_page(1, 1)
        hub.task_finished(1, 1, "completed", 0)
        await asyncio.sleep(0.05)
        events = []
        while (event := await sub.get(0.05)) is not None:
            events.append(event)
        assert len(events) < 10
        assert events[-1]["status"] == "completed" and events[-1]["progress_pct"] == 100

    asyncio.run(main())


def test_a_finished_task_event_carries_where_its_products_come_from():
    hub = ScanEventHub()
    hub.begin_job(5, [(1, 1, "A", "pending"), (2, 2, "B", "pending")])
    hub.task_finished(5, 1, "completed", 28, source="saved")
    hub.task_finished(5, 2, "completed", 3)
    tasks = hub._jobs[5].tasks
    assert tasks[1].event()["source"] == "saved"
    assert tasks[2].event()["source"] == "live"
