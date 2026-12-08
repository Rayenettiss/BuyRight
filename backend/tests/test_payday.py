from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.core.security import create_access_token
from app.models.enums import WalletOperationType
from app.models.profile import Budget, Instalment
from app.models.user import User
from app.models.wallet import PaydayDeposit, WalletTransaction
from app.services.payday import apply_payday_deposit, run_payday_deposits


def _create_user_with_budget(
    db,
    email: str,
    *,
    starting_balance: str = "1000",
    payday_amount: str | None = "2500",
    payday_day: int | None = 15,
    savings: str = "300",
) -> User:
    user = User(email=email, password_hash="test-password-hash")
    db.add(user)
    db.flush()
    db.add(
        Budget(
            user_id=user.id,
            starting_balance=Decimal(starting_balance),
            payday_amount=Decimal(payday_amount) if payday_amount is not None else None,
            payday_day=payday_day,
            savings=Decimal(savings),
        )
    )
    db.flush()
    db.refresh(user)
    return user


def test_payday_adds_payday_deducts_savings_and_active_instalments_once_per_month(db):
    user = _create_user_with_budget(
        db,
        "payday-basic@example.com",
        starting_balance="1000",
        payday_amount="2500",
        payday_day=15,
        savings="400",
    )
    # Active instalment: 250/mo
    db.add(
        Instalment(
            user_id=user.id,
            label="Laptop",
            monthly_amount=Decimal("250"),
            debit_day=5,
            months_count=6,
            start_date=date(2026, 10, 1),
        )
    )
    # Completed instalment: 100/mo for 2 months starting 2026-09-01 (elapsed=3 -> 0 remaining)
    db.add(
        Instalment(
            user_id=user.id,
            label="Old Phone",
            monthly_amount=Decimal("100"),
            debit_day=5,
            months_count=2,
            start_date=date(2026, 9, 1),
        )
    )
    # Future instalment: starts next month -> should not be deducted this month
    db.add(
        Instalment(
            user_id=user.id,
            label="Future TV",
            monthly_amount=Decimal("200"),
            debit_day=10,
            months_count=4,
            start_date=date(2027, 1, 1),
        )
    )
    db.flush()
    db.refresh(user)

    payday_date = date(2026, 12, 15)
    deposit = apply_payday_deposit(db, user, today=payday_date)
    assert deposit is not None
    assert deposit.payday_amount == Decimal("2500")
    assert deposit.savings_deducted == Decimal("400")
    assert deposit.instalments_deducted == Decimal("250")
    # Net = 2500 - 400 - 250 = 1850; new balance = 1000 + 1850 = 2850
    assert deposit.net_amount == Decimal("1850")
    assert user.budget.starting_balance == Decimal("2850")

    # Running it again on the same day or later in the same month must NOT double-credit
    second = apply_payday_deposit(db, user, today=date(2026, 12, 20))
    assert second is None
    assert user.budget.starting_balance == Decimal("2850")

    deposits = list(
        db.scalars(select(PaydayDeposit).where(PaydayDeposit.user_id == user.id))
    )
    assert len(deposits) == 1

    txs = list(
        db.scalars(select(WalletTransaction).where(WalletTransaction.user_id == user.id))
    )
    assert len(txs) == 1
    assert txs[0].kind == WalletOperationType.TOP_UP
    assert txs[0].amount == Decimal("1850")
    assert txs[0].counts_toward_limit is False

    # Running in the next month credits again
    jan_deposit = apply_payday_deposit(db, user, today=date(2027, 1, 15))
    assert jan_deposit is not None
    # In Jan 2027, Future TV (200) is also active -> 2500 - 400 - (250 + 200) = 1650
    assert jan_deposit.instalments_deducted == Decimal("450")
    assert jan_deposit.net_amount == Decimal("1650")
    assert user.budget.starting_balance == Decimal("4500")


def test_payday_not_due_before_payday_day_and_clamps_short_months(db):
    user = _create_user_with_budget(
        db,
        "payday-clamp@example.com",
        starting_balance="500",
        payday_amount="1500",
        payday_day=31,
        savings="200",
    )

    # Before Feb 28 -> not due
    assert apply_payday_deposit(db, user, today=date(2026, 2, 27)) is None
    assert user.budget.starting_balance == Decimal("500")

    # On Feb 28 -> payday_day 31 clamps to 28, so it is due
    deposit = apply_payday_deposit(db, user, today=date(2026, 2, 28))
    assert deposit is not None
    assert deposit.net_amount == Decimal("1300")
    assert user.budget.starting_balance == Decimal("1800")


def test_payday_negative_and_zero_net_amount(db):
    neg_user = _create_user_with_budget(
        db,
        "payday-neg@example.com",
        starting_balance="1000",
        payday_amount="1000",
        payday_day=1,
        savings="1200",
    )
    neg_deposit = apply_payday_deposit(db, neg_user, today=date(2026, 12, 1))
    assert neg_deposit is not None
    assert neg_deposit.net_amount == Decimal("-200")
    assert neg_user.budget.starting_balance == Decimal("800")
    tx = db.scalar(select(WalletTransaction).where(WalletTransaction.user_id == neg_user.id))
    assert tx is not None
    assert tx.kind == WalletOperationType.EXPENSE
    assert tx.amount == Decimal("200")
    assert tx.counts_toward_limit is False

    zero_user = _create_user_with_budget(
        db,
        "payday-zero@example.com",
        starting_balance="500",
        payday_amount="1000",
        payday_day=1,
        savings="1000",
    )
    zero_deposit = apply_payday_deposit(db, zero_user, today=date(2026, 12, 1))
    assert zero_deposit is not None
    assert zero_deposit.net_amount == Decimal("0")
    assert zero_deposit.wallet_transaction_id is None
    assert zero_user.budget.starting_balance == Decimal("500")
    assert apply_payday_deposit(db, zero_user, today=date(2026, 12, 2)) is None


def test_run_payday_deposits_batch_is_idempotent(db):
    u1 = _create_user_with_budget(
        db, "batch-1@example.com", starting_balance="100", payday_amount="1000", payday_day=5, savings="100"
    )
    u2 = _create_user_with_budget(
        db, "batch-2@example.com", starting_balance="200", payday_amount="2000", payday_day=20, savings="200"
    )
    u3 = _create_user_with_budget(
        db, "batch-3@example.com", starting_balance="300", payday_amount=None, payday_day=None, savings="0"
    )

    first_run = run_payday_deposits(db, today=date(2026, 12, 10))
    credited_ids = {d.user_id for d in first_run}
    assert u1.id in credited_ids
    assert u2.id not in credited_ids
    assert u3.id not in credited_ids
    assert u1.budget.starting_balance == Decimal("1000")  # 100 + 1000 - 100
    assert u2.budget.starting_balance == Decimal("200")
    assert u3.budget.starting_balance == Decimal("300")

    # Running the batch again on the same day does not double-credit u1
    second_run = run_payday_deposits(db, today=date(2026, 12, 10))
    assert second_run == []
    assert u1.budget.starting_balance == Decimal("1000")


def test_payday_deposit_api_endpoint_idempotent(client, db):
    assert client.get("/api/v1/me/wallet/payday-deposits").status_code == 401
    assert client.post("/api/v1/me/wallet/payday-deposit").status_code == 401

    user = _create_user_with_budget(
        db,
        "payday-api@example.com",
        starting_balance="1000",
        payday_amount="3000",
        payday_day=8,
        savings="500",
    )
    db.add(
        Instalment(
            user_id=user.id,
            label="Phone",
            monthly_amount=Decimal("200"),
            debit_day=5,
            months_count=6,
            start_date=date(2026, 11, 1),
        )
    )
    db.flush()
    headers = {"Authorization": f"Bearer {create_access_token(user.id)}"}

    # First call on payday -> credits 3000 - 500 - 200 = 2300 -> balance 3300
    r1 = client.post(
        "/api/v1/me/wallet/payday-deposit",
        headers=headers,
        json={"occurred_on": "2026-12-08"},
    )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["applied"] is True
    assert Decimal(d1["deposit"]["net_amount"]) == Decimal("2300")
    assert Decimal(d1["summary"]["wallet_balance"]) == Decimal("3300")

    # Second call in the same month -> applied=False, balance stays 3300
    r2 = client.post(
        "/api/v1/me/wallet/payday-deposit",
        headers=headers,
        json={"occurred_on": "2026-12-08"},
    )
    assert r2.status_code == 200, r2.text
    d2 = r2.json()
    assert d2["applied"] is False
    assert d2["deposit"] is None
    assert Decimal(d2["summary"]["wallet_balance"]) == Decimal("3300")

    # History endpoint shows 1 deposit
    listed = client.get("/api/v1/me/wallet/payday-deposits", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
