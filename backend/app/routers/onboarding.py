from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.onboarding import (
    ConfirmStepRequest,
    OnboardingProgressResponse,
    OnboardingStepKey,
)
from app.services import onboarding

router = APIRouter(prefix="/api/v1/onboarding", tags=["onboarding"])


@router.get("/progress", response_model=OnboardingProgressResponse)
def get_onboarding_progress(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> OnboardingProgressResponse:
    return onboarding.get_progress(db, user)


@router.post("/progress/{step_key}/confirm", response_model=OnboardingProgressResponse)
def confirm_onboarding_step(
    step_key: OnboardingStepKey,
    body: ConfirmStepRequest | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> OnboardingProgressResponse:
    return onboarding.confirm_step(
        db,
        user,
        step_key,
        confirm_absence=body.confirm_absence if body is not None else False,
    )
