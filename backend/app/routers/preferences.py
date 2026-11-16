from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.preferences import PreferencesReplace, PreferencesResponse
from app.services import preferences

router = APIRouter(prefix="/api/v1/preferences", tags=["preferences"])


@router.get("", response_model=PreferencesResponse)
def get_preferences(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> PreferencesResponse:
    return preferences.get_preferences(db, user)


@router.put("", response_model=PreferencesResponse)
def replace_preferences(
    body: PreferencesReplace,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PreferencesResponse:
    return preferences.replace_preferences(db, user, body)
