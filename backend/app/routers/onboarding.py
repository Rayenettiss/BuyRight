from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.onboarding import OnboardingProgress
from app.services.onboarding import (
    compute_progress,
    facts_from_user,
    sync_setup_completed,
)

router = APIRouter(prefix="/api/v1/onboarding", tags=["onboarding"])


@router.get("/progress", response_model=OnboardingProgress)
def get_progress(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OnboardingProgress:
    progress = compute_progress(facts_from_user(user))
    sync_setup_completed(db, user, progress.is_complete)
    return progress
