"""Shared atomic writes for every financial-profile API."""

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.profile import Budget, FixedExpense, Income, Instalment
from app.models.user import User
from app.schemas.financial import FinancialProfileIn
from app.services.onboarding import synchronize_progress


def apply_financial_profile(db: Session, user: User, body: FinancialProfileIn) -> None:
    """Apply only supplied sections, synchronize onboarding, and commit atomically."""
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
            values = body.budget.model_dump()
            if budget is None:
                db.add(Budget(user_id=user.id, **values))
            else:
                for key, value in values.items():
                    setattr(budget, key, value)

        db.flush()
        synchronize_progress(db, user)
        db.commit()
        db.refresh(user)
    except Exception:
        db.rollback()
        raise


def save_profile_fields(db: Session, user: User, values: dict) -> None:
    """Persist a profile edit and invalidate a stale profile confirmation."""
    try:
        for key, value in values.items():
            setattr(user, key, value)
        db.flush()
        synchronize_progress(db, user)
        db.commit()
    except Exception:
        db.rollback()
        raise
