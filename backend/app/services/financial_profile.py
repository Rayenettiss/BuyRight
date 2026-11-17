"""Shared atomic writes for every financial-profile API."""

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.profile import Budget, FixedExpense, Income, Instalment
from app.models.user import User
from app.schemas.financial import FinancialProfileIn
from app.services.onboarding import sync_setup_flag


def apply_financial_profile(db: Session, user: User, body: FinancialProfileIn) -> None:
    """Apply only supplied sections, keep the setup flag in step, and commit atomically."""
    try:
        for field, model in (
            ("incomes", Income),
            ("fixed_expenses", FixedExpense),
            ("instalments", Instalment),
        ):
            items = getattr(body, field)
            if items is None:
                continue
            db.execute(delete(model).where(model.user_id == user.id))
            db.add_all(model(user_id=user.id, **item.model_dump()) for item in items)

        if body.budget is not None:
            budget = db.scalar(select(Budget).where(Budget.user_id == user.id))
            # Only the fields the client sent: a partial budget (for example the
            # salary day from the incomes screen) must not reset the others.
            values = body.budget.model_dump(exclude_unset=True)
            if budget is None:
                db.add(Budget(user_id=user.id, **values))
            else:
                for key, value in values.items():
                    setattr(budget, key, value)

        db.flush()
        sync_setup_flag(db, user)
        db.commit()
        db.refresh(user)
    except Exception:
        db.rollback()
        raise


def save_profile_fields(db: Session, user: User, values: dict) -> None:
    """Persist a profile edit and keep the setup flag in step."""
    try:
        for key, value in values.items():
            setattr(user, key, value)
        db.flush()
        sync_setup_flag(db, user)
        db.commit()
    except Exception:
        db.rollback()
        raise
