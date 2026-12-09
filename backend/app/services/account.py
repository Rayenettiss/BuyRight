"""Account deletion: the user and every row they own, in one statement."""

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import verify_password
from app.models.user import User
from app.schemas.auth import DeleteAccountRequest

CONFIRMATION_WORD = "DELETE"


def delete_account(db: Session, user: User, body: DeleteAccountRequest) -> None:
    """Check the secret, then delete the user.

    Password accounts re-enter their password; Google-only accounts type DELETE.
    The owned rows go with the user through the database's ON DELETE CASCADE (not
    through ORM relationships: several user tables are not mapped on User). Shared
    rows (products, offers, shops, categories) are not owned by a user and stay;
    a shop the user added by link stays too (added_by_user_id is set to NULL).
    """
    if user.password_hash is not None:
        if not body.password or not verify_password(body.password, user.password_hash):
            # 400, not 401: a 401 would make the client try to refresh and log out.
            raise AppError(400, "INVALID_PASSWORD", "The password is not correct.", field="password")
    elif (body.confirmation or "").strip() != CONFIRMATION_WORD:
        raise AppError(
            400, "CONFIRMATION_REQUIRED", f"Type {CONFIRMATION_WORD} to confirm.", field="confirmation"
        )

    try:
        db.execute(delete(User).where(User.id == user.id))
        db.commit()
    except Exception:
        db.rollback()
        raise
