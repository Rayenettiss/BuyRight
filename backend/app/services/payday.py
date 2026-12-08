"""Automatic monthly payday deposit service.

On or after a user's configured ``payday_day`` in a calendar month, credits
``payday_amount`` minus ``savings`` and active monthly ``instalments`` to the
wallet balance (``Budget.starting_balance``).  A unique ``(user_id, year, month)``
record in ``payday_deposits`` guarantees that running it more than once in the
same month never double-credits.
"""

from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.enums import WalletOperationType
from app.models.profile import Budget
from app.models.user import User
from app.models.wallet import PaydayDeposit, WalletTransaction

ZERO = Decimal("0")


def effective_payday_day(payday_day: int, year: int, month: int) -> int:
    """Clamp payday_day to the last day of the given calendar month."""
    last_day = calendar.monthrange(year, month)[1]
    return min(payday_day, last_day)


def is_payday_due(budget: Budget, today: date) -> bool:
    """Return True when payday is configured and today is on or after payday_day."""
    if budget.payday_amount is None or budget.payday_amount <= ZERO:
        return False
    if budget.payday_day is None:
        return False
    return today.day >= effective_payday_day(budget.payday_day, today.year, today.month)


def active_instalments_total(user: User, today: date) -> Decimal:
    """Sum of monthly_amount for instalments active on *today*."""
    return sum(
        (
            inst.monthly_amount
            for inst in user.instalments
            if inst.start_date <= today and inst.months_remaining(today) > 0
        ),
        ZERO,
    )


def list_payday_deposits(db: Session, user_id: int) -> list[PaydayDeposit]:
    """Return all payday deposits for a user, newest first."""
    stmt = (
        select(PaydayDeposit)
        .where(PaydayDeposit.user_id == user_id)
        .order_by(PaydayDeposit.year.desc(), PaydayDeposit.month.desc(), PaydayDeposit.id.desc())
    )
    return list(db.scalars(stmt))


def apply_payday_deposit(
    db: Session,
    user: User,
    *,
    today: date | None = None,
    force: bool = False,
) -> PaydayDeposit | None:
    """Credit this month's payday minus savings and instalments if not yet credited.

    Returns the created ``PaydayDeposit`` or ``None`` if payday is not configured,
    not yet due (unless ``force=True``), or already credited for this month.
    """
    today = today or date.today()
    budget = db.scalar(select(Budget).where(Budget.user_id == user.id))
    if budget is None or budget.payday_amount is None or budget.payday_amount <= ZERO:
        return None
    if budget.payday_day is None:
        return None
    if not force and not is_payday_due(budget, today):
        return None

    already_deposited = db.scalar(
        select(PaydayDeposit.id).where(
            PaydayDeposit.user_id == user.id,
            PaydayDeposit.year == today.year,
            PaydayDeposit.month == today.month,
        )
    )
    if already_deposited is not None:
        return None

    payday_amount = budget.payday_amount
    savings_deducted = budget.savings or ZERO
    instalments_deducted = active_instalments_total(user, today)
    net_amount = payday_amount - savings_deducted - instalments_deducted

    try:
        budget.starting_balance = (budget.starting_balance or ZERO) + net_amount

        tx: WalletTransaction | None = None
        if net_amount != ZERO:
            tx = WalletTransaction(
                user_id=user.id,
                kind=(
                    WalletOperationType.TOP_UP
                    if net_amount > ZERO
                    else WalletOperationType.EXPENSE
                ),
                label=f"Payday deposit ({today:%Y-%m})",
                amount=abs(net_amount),
                counts_toward_limit=False,
                occurred_on=today,
            )
            db.add(tx)
            db.flush()

        deposit = PaydayDeposit(
            user_id=user.id,
            year=today.year,
            month=today.month,
            payday_amount=payday_amount,
            savings_deducted=savings_deducted,
            instalments_deducted=instalments_deducted,
            net_amount=net_amount,
            occurred_on=today,
            wallet_transaction_id=tx.id if tx is not None else None,
        )
        db.add(deposit)
        db.commit()
        db.refresh(deposit)
        db.refresh(user)
        return deposit
    except IntegrityError:
        db.rollback()
        return None
    except Exception:
        db.rollback()
        raise


def run_payday_deposits(
    db: Session,
    *,
    today: date | None = None,
) -> list[PaydayDeposit]:
    """Run automatic payday deposits for all eligible users for *today*."""
    today = today or date.today()
    users = list(
        db.scalars(
            select(User)
            .join(Budget)
            .where(Budget.payday_amount > ZERO, Budget.payday_day.is_not(None))
        )
    )
    created: list[PaydayDeposit] = []
    for user in users:
        deposit = apply_payday_deposit(db, user, today=today)
        if deposit is not None:
            created.append(deposit)
    return created
