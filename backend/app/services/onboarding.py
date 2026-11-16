from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.onboarding import OnboardingProgress
from app.models.profile import (
    Budget,
    FixedExpense,
    Income,
    Instalment,
    user_categories,
)
from app.models.user import User
from app.schemas.onboarding import (
    OnboardingProgressResponse,
    OnboardingStepKey,
    OnboardingStepStatus,
)

STEP_ORDER = tuple(OnboardingStepKey)
ABSENCE_STEPS = {OnboardingStepKey.EXPENSES, OnboardingStepKey.INSTALMENTS}
STEP_LABELS = {
    OnboardingStepKey.PROFILE: "Complete profile",
    OnboardingStepKey.INCOME: "Incomes",
    OnboardingStepKey.BUDGET: "Budgeting",
    OnboardingStepKey.PREFERENCES: "Shopping preferences",
    OnboardingStepKey.EXPENSES: "Fixed expenses",
    OnboardingStepKey.INSTALMENTS: "Instalments",
}


def _valid_positive(value: Decimal | None) -> bool:
    if value is None:
        return False
    try:
        return value.is_finite() and value > 0
    except (AttributeError, InvalidOperation):
        return False


def _nonempty(value: str | None) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _evidence(
    db: Session, user: User, step: OnboardingStepKey
) -> tuple[bool, object, bool]:
    """Return (data condition satisfied, signature input, any source rows exist)."""
    if step is OnboardingStepKey.PROFILE:
        data = {
            "full_name": user.full_name.strip() if user.full_name else None,
            "city": user.city.strip() if user.city else None,
            "status": user.status.value if user.status else None,
        }
        return (
            _nonempty(user.full_name)
            and _nonempty(user.city)
            and user.status is not None,
            data,
            any(data.values()),
        )

    if step is OnboardingStepKey.INCOME:
        incomes = list(
            db.scalars(
                select(Income).where(Income.user_id == user.id).order_by(Income.id)
            )
        )
        data = [
            {"id": item.id, "label": item.label, "amount": str(item.amount)}
            for item in incomes
        ]
        valid = any(
            _nonempty(item.label) and _valid_positive(item.amount) for item in incomes
        )
        return valid, data, bool(incomes)

    if step is OnboardingStepKey.BUDGET:
        budget = db.scalar(select(Budget).where(Budget.user_id == user.id))
        if budget is None:
            return False, None, False
        data = {
            "payday_amount": str(budget.payday_amount),
            "payday_day": budget.payday_day,
        }
        valid = (
            _valid_positive(budget.payday_amount)
            and budget.payday_day is not None
            and 1 <= budget.payday_day <= 31
        )
        return valid, data, True

    if step is OnboardingStepKey.PREFERENCES:
        category_ids = list(
            db.scalars(
                select(user_categories.c.category_id)
                .where(user_categories.c.user_id == user.id)
                .order_by(user_categories.c.category_id)
            )
        )
        return bool(category_ids), category_ids, bool(category_ids)

    if step is OnboardingStepKey.EXPENSES:
        expenses = list(
            db.scalars(
                select(FixedExpense)
                .where(FixedExpense.user_id == user.id)
                .order_by(FixedExpense.id)
            )
        )
        data = [
            {"id": item.id, "label": item.label, "amount": str(item.amount)}
            for item in expenses
        ]
        valid = bool(expenses) and all(
            _nonempty(item.label) and _valid_positive(item.amount) for item in expenses
        )
        return valid, data, bool(expenses)

    instalments = list(
        db.scalars(
            select(Instalment)
            .where(Instalment.user_id == user.id)
            .order_by(Instalment.id)
        )
    )
    data = [
        {
            "id": item.id,
            "label": item.label,
            "monthly_amount": str(item.monthly_amount),
            "debit_day": item.debit_day,
            "months_count": item.months_count,
            "start_date": item.start_date.isoformat()
            if isinstance(item.start_date, date)
            else None,
        }
        for item in instalments
    ]
    valid = bool(instalments) and all(
        _nonempty(item.label)
        and _valid_positive(item.monthly_amount)
        and 1 <= item.debit_day <= 31
        and item.months_count > 0
        for item in instalments
    )
    return valid, data, bool(instalments)


def _signature(data: object) -> str:
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _evaluate_progress(
    db: Session, user: User
) -> tuple[OnboardingProgressResponse, bool]:
    rows = db.scalars(
        select(OnboardingProgress).where(OnboardingProgress.user_id == user.id)
    ).all()
    progress_by_step = {OnboardingStepKey(row.step_key): row for row in rows}
    statuses: list[OnboardingStepStatus] = []
    changed = False

    for step in STEP_ORDER:
        row = progress_by_step.get(step)
        condition_met, data, has_records = _evidence(db, user, step)
        absence_still_valid = (
            step in ABSENCE_STEPS
            and row is not None
            and row.is_confirmed
            and not has_records
        )
        condition_met = condition_met or absence_still_valid
        current_signature = _signature(data)
        complete = bool(
            row
            and row.is_confirmed
            and condition_met
            and row.source_signature == current_signature
        )
        if row is not None and row.is_confirmed and not complete:
            row.is_confirmed = False
            row.confirmed_at = None
            row.source_signature = None
            changed = True
        statuses.append(
            OnboardingStepStatus(key=step, label=STEP_LABELS[step], completed=complete)
        )

    completed_count = sum(status.completed for status in statuses)
    completed = completed_count == len(STEP_ORDER)
    if user.setup_completed != completed:
        user.setup_completed = completed
        changed = True

    response = OnboardingProgressResponse(
        completed=completed,
        progress_percentage=round(completed_count / len(STEP_ORDER) * 100, 2),
        next_step=next(
            (status.key for status in statuses if not status.completed), None
        ),
        steps=statuses,
        completed_steps=completed_count,
        total_steps=len(STEP_ORDER),
        percentage=round(completed_count / len(STEP_ORDER) * 100),
        is_complete=completed,
    )
    return response, changed


def get_progress(db: Session, user: User) -> OnboardingProgressResponse:
    try:
        response, changed = _evaluate_progress(db, user)
        if changed:
            db.commit()
        return response
    except Exception:
        db.rollback()
        raise


def confirm_step(
    db: Session,
    user: User,
    step: OnboardingStepKey,
    *,
    confirm_absence: bool = False,
) -> OnboardingProgressResponse:
    try:
        # Serialize concurrent confirms for a user before the unique upsert.
        locked_user = db.scalar(
            select(User).where(User.id == user.id).with_for_update()
        )
        condition_met, evidence, has_records = _evidence(db, locked_user, step)
        if confirm_absence:
            if step not in ABSENCE_STEPS:
                raise AppError(
                    422,
                    "ABSENCE_CONFIRMATION_NOT_ALLOWED",
                    "Absence can only be confirmed for expenses or instalments",
                    field="confirm_absence",
                )
            if has_records:
                raise AppError(
                    409,
                    "ONBOARDING_STEP_HAS_DATA",
                    "Remove or complete the existing records instead of confirming absence",
                    field=step.value,
                )
            condition_met = True

        if not condition_met:
            raise AppError(
                409,
                "ONBOARDING_STEP_INCOMPLETE",
                "Required data for this onboarding step is incomplete",
                field=step.value,
            )

        source_signature = _signature(evidence)
        row = db.scalar(
            select(OnboardingProgress)
            .where(
                OnboardingProgress.user_id == locked_user.id,
                OnboardingProgress.step_key == step.value,
            )
            .with_for_update()
        )
        if row is None:
            row = OnboardingProgress(
                user_id=locked_user.id,
                step_key=step.value,
            )
            db.add(row)

        if not row.is_confirmed or row.source_signature != source_signature:
            row.is_confirmed = True
            row.confirmed_at = datetime.now(UTC)
            row.source_signature = source_signature

        db.flush()
        response, _ = _evaluate_progress(db, locked_user)
        db.commit()
        return response
    except Exception:
        db.rollback()
        raise


def synchronize_progress(db: Session, user: User) -> OnboardingProgressResponse:
    """Invalidate stale confirmations and sync the legacy setup_completed flag.

    Call inside the transaction that changes a step's source data.
    """
    response, changed = _evaluate_progress(db, user)
    if changed:
        db.flush()
    return response
