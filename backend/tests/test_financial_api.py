from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.security import create_access_token
from app.models.onboarding import OnboardingProgress
from app.models.profile import Budget, FixedExpense, Income, Instalment
from app.models.user import User


def _user(db, email: str):
    user = User(email=email, password_hash="test-password-hash")
    db.add(user)
    db.flush()
    return user, {"Authorization": f"Bearer {create_access_token(user.id)}"}


def _confirm(client, headers, step):
    return client.post(f"/api/v1/onboarding/progress/{step}/confirm", headers=headers)


def _progress_row(db, user_id: int, step: str):
    return db.scalar(
        select(OnboardingProgress).where(
            OnboardingProgress.user_id == user_id,
            OnboardingProgress.step_key == step,
        )
    )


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


@pytest.mark.parametrize(
    ("step", "seed", "payload"),
    [
        (
            "income",
            lambda user_id: Income(
                user_id=user_id, label="Salary", amount=Decimal("2000")
            ),
            {"incomes": [{"label": "Salary revised", "amount": 2100}]},
        ),
        (
            "expenses",
            lambda user_id: FixedExpense(
                user_id=user_id, label="Rent", amount=Decimal("500")
            ),
            {"fixed_expenses": [{"label": "Rent revised", "amount": 550}]},
        ),
        (
            "instalments",
            lambda user_id: Instalment(
                user_id=user_id,
                label="Loan",
                monthly_amount=Decimal("300"),
                debit_day=5,
                months_count=12,
                start_date=date(2026, 1, 1),
            ),
            {
                "instalments": [
                    {
                        "label": "Loan revised",
                        "monthly_amount": 350,
                        "debit_day": 5,
                        "months_count": 12,
                        "start_date": "2026-01-01",
                    }
                ]
            },
        ),
        (
            "budget",
            lambda user_id: Budget(
                user_id=user_id,
                payday_amount=Decimal("2000"),
                payday_day=25,
            ),
            {
                "budget": {
                    "starting_balance": 100,
                    "payday_amount": 2100,
                    "payday_day": 25,
                    "savings": 50,
                    "monthly_purchase_limit": 500,
                    "max_instalment": 250,
                    "payment_methods": ["cash"],
                }
            },
        ),
    ],
)
def test_financial_profile_change_invalidates_confirmed_step(
    client, db, step, seed, payload
):
    user, headers = _user(db, f"financial-invalidate-{step}@example.com")
    db.add(seed(user.id))
    db.flush()
    assert _confirm(client, headers, step).status_code == 200

    response = client.put("/api/v1/me/financial-profile", headers=headers, json=payload)

    assert response.status_code == 200, response.text
    row = _progress_row(db, user.id, step)
    assert row is not None and row.is_confirmed is False


def test_financial_endpoints_require_authentication(client):
    response = client.put(
        "/api/v1/me/financial-profile",
        json={"incomes": [{"label": "Salary", "amount": 1000}]},
    )
    assert response.status_code == 401
