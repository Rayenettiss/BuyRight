"""Setup state of the logged-in user (the onboarding wizard's four screens)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.onboarding import SetupSection, SetupState
from app.services import onboarding

router = APIRouter(prefix="/api/v1/me/onboarding", tags=["onboarding"])


@router.get("", response_model=SetupState)
def get_setup(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> SetupState:
    """Each section's status, the next one to do and what the app can do yet."""
    return onboarding.get_state(db, user)


@router.post("/{section}/skip", response_model=SetupState)
def skip_section(
    section: SetupSection,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SetupState:
    """Skip for now on a screen. The profile cannot be skipped."""
    return onboarding.skip_section(db, user, section)


@router.post("/finish", response_model=SetupState)
def finish_setup(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> SetupState:
    """The user left the last screen. Needs a complete profile."""
    return onboarding.finish(db, user)
