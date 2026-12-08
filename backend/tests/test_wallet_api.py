from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.core.security import create_access_token
from app.models.profile import Budget, Instalment
from app.models.user import User


def _user_with_budget(db, email: str):
    user = User(email=email, password_hash="test-password-hash")
    db.add(user)
    db.flush()
    db.add(
        Budget(
            user_id=user.id,
            starting_balance=Decimal("1000"),
            payday_amount=Decimal("2000"),
            payday_day=25,
            savings=Decimal("200"),
            monthly_purchase_limit=Decimal("500"),
            max_instalment=Decimal("300"),
        )
    )
    db.flush()
    return user, {"Authorization": f"Bearer {create_access_token(user.id)}"}


def test_wallet_top_up_expense_instalment_and_undo(client, db):
    user, headers = _user_with_budget(db, "wallet-ops@example.com")
    today = date.today()

    # 1. Top-up +250 -> wallet 1250, available 1050, used 0
    r1 = client.post(
        "/api/v1/me/wallet/top-up",
        headers=headers,
        json={"amount": 250, "label": "Bonus"},
    )
    assert r1.status_code == 201, r1.text
    s1 = r1.json()["summary"]
    assert Decimal(s1["wallet_balance"]) == Decimal("1250")
    assert Decimal(s1["available"]) == Decimal("1050")
    assert Decimal(s1["monthly_purchase_used"]) == Decimal("0")

    # 2. Expense 120 (counts toward limit) -> wallet 1130, available 930, used 120
    r2 = client.post(
        "/api/v1/me/wallet/expense",
        headers=headers,
        json={"label": "Headphones", "amount": 120, "counts_toward_limit": True},
    )
    assert r2.status_code == 201, r2.text
    s2 = r2.json()["summary"]
    assert Decimal(s2["wallet_balance"]) == Decimal("1130")
    assert Decimal(s2["available"]) == Decimal("930")
    assert Decimal(s2["monthly_purchase_used"]) == Decimal("120")
    assert Decimal(s2["monthly_purchase_remaining"]) == Decimal("380")

    # 3. Instalment 150/mo starting today -> instalments_before_next_payday +150, available 780, used 270
    r3 = client.post(
        "/api/v1/me/wallet/instalment",
        headers=headers,
        json={
            "label": "Laptop 6x",
            "monthly_amount": 150,
            "months_count": 6,
            "debit_day": today.day,
            "start_date": today.isoformat(),
            "counts_toward_limit": True,
        },
    )
    assert r3.status_code == 201, r3.text
    s3 = r3.json()["summary"]
    assert Decimal(s3["available"]) == Decimal("780")
    assert Decimal(s3["monthly_purchase_used"]) == Decimal("270")
    assert Decimal(s3["monthly_purchase_remaining"]) == Decimal("230")
    assert db.scalar(select(Instalment).where(Instalment.user_id == user.id)) is not None

    # 4. List transactions
    listed = client.get("/api/v1/me/wallet/transactions", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 3

    # 5. Undo the instalment -> available back to 930, used back to 120
    inst_tx_id = r3.json()["transaction"]["id"]
    d1 = client.delete(f"/api/v1/me/wallet/transactions/{inst_tx_id}", headers=headers)
    assert d1.status_code == 200
    assert Decimal(d1.json()["available"]) == Decimal("930")
    assert Decimal(d1.json()["monthly_purchase_used"]) == Decimal("120")
    assert db.scalar(select(Instalment).where(Instalment.user_id == user.id)) is None


def test_wallet_endpoints_require_authentication_and_valid_input(client, db):
    assert client.get("/api/v1/me/wallet/transactions").status_code == 401
    assert client.post("/api/v1/me/wallet/top-up", json={"amount": 100}).status_code == 401

    _, headers = _user_with_budget(db, "wallet-val@example.com")
    bad_amount = client.post(
        "/api/v1/me/wallet/top-up",
        headers=headers,
        json={"amount": 0, "label": "Zero"},
    )
    assert bad_amount.status_code == 422

    bad_label = client.post(
        "/api/v1/me/wallet/expense",
        headers=headers,
        json={"label": "   ", "amount": 50},
    )
    assert bad_label.status_code == 422
