"""Wallet operations: top-up, expense, instalment, and limit-used tracking."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.enums import WalletOperationType
from app.models.profile import Budget, Instalment
from app.models.user import User
from app.models.wallet import WalletTransaction

ZERO = Decimal("0")


def monthly_purchase_used(
    transactions: Iterable[WalletTransaction],
    today: date,
) -> Decimal:
    """Sum of limit-counting wallet operations in the current calendar month."""
    return sum(
        (
            tx.amount
            for tx in transactions
            if tx.counts_toward_limit
            and tx.occurred_on.year == today.year
            and tx.occurred_on.month == today.month
        ),
        ZERO,
    )


def list_transactions(db: Session, user_id: int) -> list[WalletTransaction]:
    """Return all wallet transactions for a user, newest first."""
    stmt = (
        select(WalletTransaction)
        .where(WalletTransaction.user_id == user_id)
        .order_by(WalletTransaction.occurred_on.desc(), WalletTransaction.id.desc())
    )
    return list(db.scalars(stmt))


def record_top_up(
    db: Session,
    user: User,
    *,
    amount: Decimal,
    label: str,
    occurred_on: date,
) -> WalletTransaction:
    """Add funds to the wallet balance and record a top-up transaction."""
    try:
        budget = _get_or_create_budget(db, user)
        budget.starting_balance = (budget.starting_balance or ZERO) + amount
        tx = WalletTransaction(
            user_id=user.id,
            kind=WalletOperationType.TOP_UP,
            label=label.strip(),
            amount=amount,
            counts_toward_limit=False,
            occurred_on=occurred_on,
        )
        db.add(tx)
        db.commit()
        db.refresh(tx)
        db.refresh(user)
        return tx
    except Exception:
        db.rollback()
        raise


def record_expense(
    db: Session,
    user: User,
    *,
    amount: Decimal,
    label: str,
    counts_toward_limit: bool,
    occurred_on: date,
) -> WalletTransaction:
    """Deduct an expense from the wallet balance and optionally count toward monthly limit."""
    try:
        budget = _get_or_create_budget(db, user)
        budget.starting_balance = (budget.starting_balance or ZERO) - amount
        tx = WalletTransaction(
            user_id=user.id,
            kind=WalletOperationType.EXPENSE,
            label=label.strip(),
            amount=amount,
            counts_toward_limit=counts_toward_limit,
            occurred_on=occurred_on,
        )
        db.add(tx)
        db.commit()
        db.refresh(tx)
        db.refresh(user)
        return tx
    except Exception:
        db.rollback()
        raise


def record_instalment(
    db: Session,
    user: User,
    *,
    label: str,
    monthly_amount: Decimal,
    months_count: int,
    debit_day: int,
    start_date: date,
    counts_toward_limit: bool,
) -> WalletTransaction:
    """Create an instalment commitment and record its wallet operation."""
    clean_label = label.strip()
    try:
        instalment = Instalment(
            user_id=user.id,
            label=clean_label,
            monthly_amount=monthly_amount,
            debit_day=debit_day,
            months_count=months_count,
            start_date=start_date,
        )
        db.add(instalment)
        db.flush()

        tx = WalletTransaction(
            user_id=user.id,
            kind=WalletOperationType.INSTALMENT,
            label=clean_label,
            amount=monthly_amount,
            counts_toward_limit=counts_toward_limit,
            instalment_id=instalment.id,
            occurred_on=start_date,
        )
        db.add(tx)
        db.commit()
        db.refresh(tx)
        db.refresh(user)
        return tx
    except Exception:
        db.rollback()
        raise


def delete_transaction(db: Session, user: User, transaction_id: int) -> None:
    """Reverse a wallet operation's effect on balance/instalments and delete it."""
    tx = db.scalar(
        select(WalletTransaction).where(
            WalletTransaction.id == transaction_id,
            WalletTransaction.user_id == user.id,
        )
    )
    if tx is None:
        raise AppError(404, "WALLET_TRANSACTION_NOT_FOUND", "Wallet transaction not found.")

    try:
        if tx.kind == WalletOperationType.TOP_UP:
            budget = _get_or_create_budget(db, user)
            budget.starting_balance = (budget.starting_balance or ZERO) - tx.amount
        elif tx.kind == WalletOperationType.EXPENSE:
            budget = _get_or_create_budget(db, user)
            budget.starting_balance = (budget.starting_balance or ZERO) + tx.amount
        elif tx.kind == WalletOperationType.INSTALMENT and tx.instalment_id is not None:
            db.execute(
                delete(Instalment).where(
                    Instalment.id == tx.instalment_id,
                    Instalment.user_id == user.id,
                )
            )

        db.delete(tx)
        db.commit()
        db.refresh(user)
    except Exception:
        db.rollback()
        raise


def _get_or_create_budget(db: Session, user: User) -> Budget:
    budget = db.scalar(select(Budget).where(Budget.user_id == user.id))
    if budget is None:
        budget = Budget(user_id=user.id, starting_balance=ZERO, savings=ZERO)
        db.add(budget)
        db.flush()
    return budget
