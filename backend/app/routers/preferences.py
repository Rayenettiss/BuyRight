from fastapi import APIRouter, BackgroundTasks, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.jobs import RescanOut
from app.schemas.preferences import (
    PreferencesReplace,
    PreferencesResponse,
    PreferencesSaved,
)
from app.services import preferences, rescan

router = APIRouter(prefix="/api/v1/preferences", tags=["preferences"])


@router.get("", response_model=PreferencesResponse)
def get_preferences(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> PreferencesResponse:
    return preferences.get_preferences(db, user)


@router.put("", response_model=PreferencesSaved)
def replace_preferences(
    body: PreferencesReplace,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PreferencesSaved:
    """Replace categories and wanted products; a change starts a new scan."""
    before = rescan.scan_inputs(db, user)
    saved = preferences.replace_preferences(db, user, body)
    started = rescan.rescan_if_changed(db, user, before, background_tasks)
    return PreferencesSaved(
        **saved.model_dump(), rescan=RescanOut(status=started.status, job_id=started.job_id)
    )
