"""Monthly payday deposit service.

Model (#115): the wallet is the money the user really has. On the salary day the
wallet receives what is left of the income once the fixed obligations are paid, i.e.
the rule 1 remainder ``income + other income − fixed expenses − active instalments``
(never below 0). The instalments are paid out of the salary before it reaches the
wallet, so they are not debited again. The savings are a fixed reserve *inside* the
wallet (subtracted by rule 2) and are never touched here.

Rule 2 reserves the instalments the wallet still owes in the current pay cycle and
nothing once this cycle's salary is deposited. The first deposit ever also settles
the debits owed since the budget was set, so they are counted once.

A unique ``(user_id, year, month)`` record in ``payday_deposits`` guarantees that
running the deposit more than once in a month never double-credits. It is applied
when the app reads the financial summary (catch-up on read, missed months are not
caught up), by ``scripts/run_payday_deposits.py`` and by the manual endpoint.
"""

from __future__ import annotations

import calendar
import logging
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.enums import WalletOperationType
from app.models.profile import Budget, Instalment
from app.models.user import User
from app.models.wallet import PaydayDeposit, WalletTransaction
from app.services import notifications
from app.services.financial import (
    IncomeData,
    InstalmentData,
    add_months,
    debit_dates,
    on_day,
    pay_cycle,
    payday_deposit_amount,
    total_fixed_expenses,
    total_income,
)
from app.services.onboarding import budget_is_set

log = logging.getLogger(__name__)

ZERO = Decimal("0")


def effective_payday_day(payday_day: int, year: int, month: int) -> int:
    """Clamp payday_day to the last day of the given calendar month."""
    last_day = calendar.monthrange(year, month)[1]
    return min(payday_day, last_day)


def owed_since(budget: Budget | None) -> date | None:
    """Debits before the day the budget was created were never owed by the wallet."""
    created = getattr(budget, "created_at", None)
    return created.date() if created is not None else None


def is_payday_due(budget: Budget, today: date) -> bool:
    """True when the budget screen is saved, today is on or after this month's payday
    (clamped to the month end) and that payday is after the budget was created."""
    if not budget_is_set(budget) or budget.payday_day is None:
        return False
    payday = on_day(today.year, today.month, budget.payday_day)
    if today < payday:
        return False
    created = owed_since(budget)
    return created is None or payday > created


def instalment_data(inst: Instalment, today: date) -> InstalmentData:
    """The pure value object of an instalment row."""
    return InstalmentData(
        monthly_amount=inst.monthly_amount,
        debit_day=inst.debit_day,
        months_remaining=inst.months_remaining(today),
        start_date=inst.start_date,
        months_count=inst.months_count,
    )


def salary_received_this_cycle(user: User, today: date) -> bool:
    """True when the salary of the pay cycle containing *today* is already deposited."""
    budget = user.budget
    if budget is None or budget.payday_day is None:
        return False
    cycle_start, _ = pay_cycle(budget.payday_day, today)
    return any(
        d.year == cycle_start.year and d.month == cycle_start.month
        for d in getattr(user, "payday_deposits", ())
    )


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


def _gross_income(user: User) -> Decimal:
    return total_income(
        [
            IncomeData(
                amount=i.amount,
                is_variable=i.is_variable,
                monthly_history=[Decimal(str(v)) for v in i.monthly_history]
                if i.monthly_history
                else [],
            )
            for i in user.incomes
        ]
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
    """Add this month's salary to the wallet if it is due and not yet deposited.

    The deposit is the rule 1 remainder (income − fixed expenses − active
    instalments), never below 0. The very first deposit also settles the instalment
    debits owed since the budget was set. When nothing is left, a record with
    ``net_amount`` 0 is stored and the wallet is untouched (never a silent debit).

    Returns the created ``PaydayDeposit`` or ``None`` if the budget is not set, there
    is no income, the salary is not yet due (unless ``force=True``) or it was already
    deposited this month.
    """
    today = today or date.today()
    budget = db.scalar(select(Budget).where(Budget.user_id == user.id))
    if budget is None or not budget_is_set(budget) or budget.payday_day is None:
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

    gross = _gross_income(user)
    if gross <= ZERO:
        return None

    fixed = total_fixed_expenses([e.amount for e in user.fixed_expenses])
    inst = active_instalments_total(user, today)

    settle = ZERO
    any_deposit = db.scalar(
        select(PaydayDeposit.id).where(PaydayDeposit.user_id == user.id).limit(1)
    )
    if any_deposit is None:
        this_payday = on_day(today.year, today.month, budget.payday_day)
        year, month = add_months(today.year, today.month, -1)
        previous_payday = on_day(year, month, budget.payday_day)
        since = max(previous_payday, owed_since(budget) or previous_payday)
        settle = sum(
            (
                i.monthly_amount * len(debit_dates(instalment_data(i, today), since, this_payday))
                for i in user.instalments
            ),
            ZERO,
        )

    net_amount = payday_deposit_amount(gross - fixed - inst - settle)

    try:
        tx: WalletTransaction | None = None
        if net_amount > ZERO:
            budget.starting_balance = (budget.starting_balance or ZERO) + net_amount
            tx = WalletTransaction(
                user_id=user.id,
                kind=WalletOperationType.TOP_UP,
                label=f"Salary ({today:%B %Y})",
                amount=net_amount,
                counts_toward_limit=False,
                occurred_on=today,
            )
            db.add(tx)
            db.flush()

        deposit = PaydayDeposit(
            user_id=user.id,
            year=today.year,
            month=today.month,
            payday_amount=gross,
            fixed_expenses_deducted=fixed,
            savings_deducted=ZERO,
            instalments_deducted=inst + settle,
            net_amount=net_amount,
            occurred_on=today,
            wallet_transaction_id=tx.id if tx is not None else None,
        )
        db.add(deposit)
        db.commit()
        db.refresh(deposit)
        db.refresh(user)
    except IntegrityError:
        db.rollback()
        return None
    except Exception:
        db.rollback()
        raise

    # A notification failure never breaks the deposit.
    try:
        notifications.notify_payday(db, user, deposit)
    except Exception:
        db.rollback()
        log.warning("Payday notification failed for user %s", user.id, exc_info=True)
    return deposit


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
            .where(Budget.payday_day.is_not(None), Budget.max_instalment.is_not(None))
        )
    )
    created: list[PaydayDeposit] = []
    for user in users:
        deposit = apply_payday_deposit(db, user, today=today)
        if deposit is not None:
            created.append(deposit)
    return created
