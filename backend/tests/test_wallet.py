from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from app.models.enums import WalletOperationType
from app.models.profile import Instalment
from app.models.wallet import WalletTransaction
from app.routers.financial import build_financial_summary
from app.services.products import build_financial_context
from app.services.wallet import monthly_purchase_used


def _tx(
    kind: WalletOperationType,
    amount: str,
    *,
    occurred_on: date,
    counts_toward_limit: bool = True,
) -> WalletTransaction:
    return WalletTransaction(
        user_id=1,
        kind=kind,
        label="Item",
        amount=Decimal(amount),
        counts_toward_limit=counts_toward_limit,
        occurred_on=occurred_on,
    )


def test_monthly_purchase_used_sums_only_current_month_limit_transactions():
    today = date(2026, 12, 8)
    transactions = [
        _tx(WalletOperationType.TOP_UP, "500", occurred_on=today, counts_toward_limit=False),
        _tx(WalletOperationType.EXPENSE, "120", occurred_on=date(2026, 12, 2), counts_toward_limit=True),
        _tx(WalletOperationType.EXPENSE, "80", occurred_on=date(2026, 12, 8), counts_toward_limit=False),
        _tx(WalletOperationType.INSTALMENT, "150", occurred_on=date(2026, 12, 8), counts_toward_limit=True),
        _tx(WalletOperationType.EXPENSE, "300", occurred_on=date(2026, 11, 29), counts_toward_limit=True),
    ]

    assert monthly_purchase_used(transactions, today) == Decimal("270")


def test_summary_and_verdict_context_reflect_wallet_transactions_and_instalments():
    today = date(2026, 12, 8)
    budget = SimpleNamespace(
        starting_balance=Decimal("1000"),
        payday_amount=Decimal("2000"),
        payday_day=25,
        savings=Decimal("200"),
        monthly_purchase_limit=Decimal("600"),
        monthly_limit_mode="fixed",
        monthly_limit_percent=None,
        max_instalment=Decimal("300"),
        payment_methods=["card"],
    )
    instalment = Instalment(
        user_id=1,
        label="Phone 6x",
        monthly_amount=Decimal("150"),
        debit_day=10,
        months_count=6,
        start_date=date(2026, 12, 8),
    )
    user = SimpleNamespace(
        incomes=[
            SimpleNamespace(
                label="Salary",
                amount=Decimal("2000"),
                is_variable=False,
                monthly_history=[],
            )
        ],
        fixed_expenses=[],
        instalments=[instalment],
        budget=budget,
        wallet_transactions=[
            _tx(WalletOperationType.EXPENSE, "120", occurred_on=today, counts_toward_limit=True),
            _tx(WalletOperationType.INSTALMENT, "150", occurred_on=today, counts_toward_limit=True),
        ],
    )

    summary = build_financial_summary(user, today)
    assert summary.available == Decimal("650")  # 1000 - 200 - 150
    assert summary.monthly_purchase_used == Decimal("270")
    assert summary.monthly_purchase_remaining == Decimal("330")

    ctx = build_financial_context(user, today)
    assert ctx.available_amount == Decimal("650")
    assert ctx.monthly_limit_remaining == Decimal("330")
