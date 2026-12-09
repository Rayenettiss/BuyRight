import asyncio
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, Path, WebSocket
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.core.db import SessionLocal, get_db
from app.core.deps import get_current_user
from app.core.errors import AppError
from app.core.security import decode_token
from app.models.jobs import JobStatus
from app.models.user import User
from app.schemas.jobs import FirstScrapeRequest, ScrapeJobCreated, ScrapeJobRead
from app.services import jobs
from app.services.scan_events import hub
from app.services.scan_runner import run_scan_job

log = logging.getLogger("app")

AUTH_TIMEOUT = 5.0
POLL_SECONDS = 1.0
WS_BAD_TOKEN = 4401
WS_NOT_FOUND = 4404
_FINISHED = (JobStatus.COMPLETED, JobStatus.PARTIAL, JobStatus.FAILED)

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.post("/first-scrape", response_model=ScrapeJobCreated, status_code=201)
def create_first_scrape(
    background_tasks: BackgroundTasks,
    body: FirstScrapeRequest | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Start a first-scrape job: one task per selected shop."""
    created = jobs.create_first_scrape(db, user, body.shop_ids if body else None)
    # Always use the live scan runner (hub-compatible). The `simulate` flag is kept
    # for API compatibility but must not select the legacy scraper pipeline.
    background_tasks.add_task(run_scan_job, created.id)
    return created


@router.post("/{job_id}/simulate", response_model=ScrapeJobRead)
def simulate_job(
    background_tasks: BackgroundTasks,
    job_id: int = Path(gt=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Re-run a job using the live scan runner (hub-compatible, no legacy scraper)."""
    job = jobs.get_job(db, user, job_id)
    background_tasks.add_task(run_scan_job, job_id)
    return job


@router.get("/{job_id}", response_model=ScrapeJobRead)
def get_job(
    job_id: int = Path(gt=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Return job status and per-shop progress."""
    return jobs.get_job(db, user, job_id)


@router.get("", response_model=list[ScrapeJobRead])
def list_jobs(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List all scrape jobs for the current user (newest first)."""
    return jobs.list_jobs(db, user)


def _open_session() -> Session:
    """Own DB session for threadpool work (never share request-scoped sessions)."""
    return SessionLocal()


def _authorize(token: str, job_id: int) -> tuple[dict | int, int | None]:
    """The snapshot of the job, or the WebSocket close code to use.

    Opens its own session: this runs in a threadpool, so it must never share the
    request-scoped session used by the endpoint.
    """
    db = _open_session()
    try:
        try:
            user_id = decode_token(token, "access")
        except AppError:
            return WS_BAD_TOKEN, None
        user = db.get(User, user_id)
        if user is None:
            return WS_BAD_TOKEN, None
        try:
            snapshot = jobs.job_snapshot(db, user, job_id)
        except AppError:
            return WS_NOT_FOUND, None  # unknown job, or someone else's
        db.commit()  # read only: release any connection before waiting for events
        return snapshot, user_id
    finally:
        db.close()


def _poll(user_id: int, job_id: int) -> dict | None:
    """Poll the job state from its own session (safe to run in a threadpool)."""
    db = _open_session()
    try:
        user = db.get(User, user_id)
        snapshot = jobs.job_snapshot(db, user, job_id) if user else None
        db.commit()
        return snapshot
    finally:
        db.close()


@router.websocket("/{job_id}/ws")
async def job_events(websocket: WebSocket, job_id: int) -> None:
    """Live progress of a job. Protocol (JSON text messages):

    client -> server, within 5 s of connecting: ``{"type":"auth","token":"<access token>"}``
    (not in the URL: URLs end up in logs). Bad or missing token: close 4401; job not
    found or not the user's: close 4404.

    server -> client: ``snapshot`` (the job as GET /jobs/{id}, plus ``pages_planned``
    and ``pages_done`` per task), then ``task``, ``product`` and ``job`` events, then
    ``done`` and a normal close (1000). A finished job gets snapshot + done.
    """
    await websocket.accept()
    try:
        message = await asyncio.wait_for(websocket.receive_json(), AUTH_TIMEOUT)
        token = message["token"] if message.get("type") == "auth" else None
    except Exception:
        token = None
    if not isinstance(token, str):
        await websocket.close(WS_BAD_TOKEN)
        return
    # Subscribe before reading the state, so no event falls between the two.
    sub = hub.subscribe(job_id)
    try:
        result = await run_in_threadpool(_authorize, token, job_id)
        snapshot, user_id = result
        if isinstance(snapshot, int) or user_id is None:
            await websocket.close(snapshot if isinstance(snapshot, int) else WS_BAD_TOKEN)
            return
        await websocket.send_json(snapshot)
        if snapshot["status"] in _FINISHED:
            await websocket.send_json(
                {"type": "done", "status": snapshot["status"], "total_products": snapshot["total_products"]}
            )
            await websocket.close(1000)
            return
        last = {t["id"]: (t["status"], t["products_found"]) for t in snapshot["shop_tasks"]}
        while True:
            event = await sub.get(timeout=POLL_SECONDS)
            if event is None:
                if hub.progress(job_id) is not None:
                    continue  # the scan runs here: events will come
                # The scan is not (yet) running in this process: follow the database.
                polled = await run_in_threadpool(_poll, user_id, job_id)
                if polled is None:
                    break
                for task in polled["shop_tasks"]:
                    state = (task["status"], task["products_found"])
                    if last.get(task["id"]) != state:
                        last[task["id"]] = state
                        await websocket.send_json(
                            {
                                "type": "task",
                                "task_id": task["id"],
                                "shop_id": task["shop_id"],
                                "shop_name": task["shop_name"],
                                "status": task["status"],
                                "progress_pct": task["progress_pct"],
                                "pages_planned": 0,
                                "pages_done": 0,
                                "products_found": task["products_found"],
                            }
                        )
                if polled["status"] in _FINISHED:
                    await websocket.send_json(
                        {"type": "job", "status": polled["status"], "progress_pct": 100}
                    )
                    event = {
                        "type": "done",
                        "status": polled["status"],
                        "total_products": polled["total_products"],
                    }
                else:
                    continue
            await websocket.send_json(event)
            if event["type"] == "done":
                await websocket.close(1000)
                return
    except Exception as exc:  # client gone (or a send failed): just stop
        log.debug("Job %s websocket ended: %s", job_id, exc)
    finally:
        sub.close()
