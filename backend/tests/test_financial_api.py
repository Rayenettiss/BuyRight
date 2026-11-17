from decimal import Decimal

from sqlalchemy import select

from app.core.security import create_access_token
from app.models.profile import FixedExpense, Income
from app.models.user import User


def _user(db, email: str):
    user = User(email=email, password_hash="test-password-hash")
    db.add(user)
    db.flush()
    return user, {"Authorization": f"Bearer {create_access_token(user.id)}"}


def test_financial_profile_partial_update_preserves_omitted_sections(client, db):
    user, headers = _user(db, "financial-partial@example.com")
    db.add_all(
        [
            Income(user_id=user.id, label="Salary", amount=Decimal("2000")),
            FixedExpense(user_id=user.id, label="Rent", amount=Decimal("500")),
        ]
    )
    db.flush()

    response = client.put(
        "/api/v1/me/financial-profile",
        headers=headers,
        json={"incomes": [{"label": "New salary", "amount": 2500}]},
    )

    assert response.status_code == 200, response.text
    assert [
        row.label for row in db.scalars(select(Income).where(Income.user_id == user.id))
    ] == ["New salary"]
    assert [
        row.label
        for row in db.scalars(
            select(FixedExpense).where(FixedExpense.user_id == user.id)
        )
    ] == ["Rent"]


def test_financial_endpoints_require_authentication(client):
    response = client.put(
        "/api/v1/me/financial-profile",
        json={"incomes": [{"label": "Salary", "amount": 1000}]},
    )
    assert response.status_code == 401
