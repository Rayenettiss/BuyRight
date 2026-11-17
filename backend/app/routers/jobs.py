from fastapi import APIRouter, BackgroundTasks, Depends, Path
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.jobs import FirstScrapeRequest, ScrapeJobCreated, ScrapeJobRead
from app.services import jobs
from app.services.scan_runner import run_scan_job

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
    if body and body.simulate:
        background_tasks.add_task(jobs.simulate_job_progress, created.id)
    else:
        background_tasks.add_task(run_scan_job, created.id)
    return created


@router.post("/{job_id}/simulate", response_model=ScrapeJobRead)
def simulate_job(
    background_tasks: BackgroundTasks,
    job_id: int = Path(gt=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Trigger background step-by-step simulation for a job."""
    job = jobs.get_job(db, user, job_id)
    background_tasks.add_task(jobs.simulate_job_progress, job_id)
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
