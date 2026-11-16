from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.db import SessionLocal, get_db
from app.core.security import create_access_token
from app.main import app
from app.models.enums import UserStatus
from app.models.onboarding import OnboardingProgress
from app.models.profile import Budget, Category, FixedExpense, Income, Instalment
from app.models.user import User

PROGRESS_URL = "/api/v1/onboarding/progress"


def _user(db, email: str, *, profile_complete: bool = False):
    user = User(
        email=email,
        password_hash="test-password-hash",
        full_name="Test User" if profile_complete else None,
        city="Tunis" if profile_complete else None,
        status=UserStatus.STUDENT if profile_complete else None,
    )
    db.add(user)
    db.flush()
    return user, {"Authorization": f"Bearer {create_access_token(user.id)}"}


def _confirm(client, headers, step: str, body: dict | None = None):
    return client.post(f"{PROGRESS_URL}/{step}/confirm", headers=headers, json=body)


def _register(client, email: str):
    return client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct-horse"},
    )


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_new_user_starts_with_empty_progress(client, db):
    _, headers = _user(db, "onboarding-new@example.com")

    response = client.get(PROGRESS_URL, headers=headers)

    assert response.status_code == 200
    assert response.json() == {
        "completed": False,
        "progress_percentage": 0.0,
        "next_step": "profile",
        "completed_steps": 0,
        "total_steps": 6,
        "percentage": 0,
        "is_complete": False,
        "steps": [
            {"key": "profile", "label": "Complete profile", "completed": False},
            {"key": "income", "label": "Incomes", "completed": False},
            {"key": "budget", "label": "Budgeting", "completed": False},
            {
                "key": "preferences",
                "label": "Shopping preferences",
                "completed": False,
            },
            {"key": "expenses", "label": "Fixed expenses", "completed": False},
            {"key": "instalments", "label": "Instalments", "completed": False},
        ],
    }


@pytest.mark.parametrize("step", ["profile", "income", "budget", "preferences"])
def test_data_backed_steps_cannot_be_confirmed_when_incomplete(client, db, step):
    user, headers = _user(db, f"incomplete-{step}@example.com")
    if step == "budget":
        db.add(Budget(user_id=user.id))  # zero defaults are not sufficient evidence
        db.flush()

    response = _confirm(client, headers, step)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ONBOARDING_STEP_INCOMPLETE"
    assert (
        db.scalar(
            select(OnboardingProgress.id).where(
                OnboardingProgress.user_id == user.id,
                OnboardingProgress.step_key == step,
            )
        )
        is None
    )


def test_zero_income_is_not_valid_completion_evidence(client, db):
    user, headers = _user(db, "onboarding-zero-income@example.com")
    db.add(Income(user_id=user.id, label="Salary", amount=Decimal("0.000")))
    db.flush()

    response = _confirm(client, headers, "income")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ONBOARDING_STEP_INCOMPLETE"


def test_valid_data_steps_confirm_and_progress_is_persisted(client, db):
    user, headers = _user(db, "onboarding-valid@example.com", profile_complete=True)
    category = Category(name="Onboarding preference category")
    db.add(category)
    db.flush()
    db.add_all(
        [
            Income(user_id=user.id, label="Salary", amount=Decimal("2500.000")),
            Budget(
                user_id=user.id,
                payday_amount=Decimal("2500.000"),
                payday_day=1,
            ),
            FixedExpense(user_id=user.id, label="Rent", amount=Decimal("700.000")),
            Instalment(
                user_id=user.id,
                label="Car loan",
                monthly_amount=Decimal("300.000"),
                debit_day=5,
                months_count=12,
                start_date=date(2026, 1, 1),
            ),
        ]
    )
    user.categories = [category]
    db.flush()

    response = None
    for step in (
        "profile",
        "income",
        "budget",
        "preferences",
        "expenses",
        "instalments",
    ):
        response = _confirm(client, headers, step)
        assert response.status_code == 200, response.text

    body = response.json()
    assert body["completed"] is True
    assert body["progress_percentage"] == 100.0
    assert body["next_step"] is None
    assert all(step["completed"] for step in body["steps"])
    assert db.get(User, user.id).setup_completed is True
    progress_rows = db.scalars(
        select(OnboardingProgress).where(OnboardingProgress.user_id == user.id)
    ).all()
    assert len(progress_rows) == 6
    assert all(row.is_confirmed and row.confirmed_at for row in progress_rows)


@pytest.mark.parametrize("step", ["expenses", "instalments"])
def test_user_can_explicitly_confirm_absence(client, db, step):
    user, headers = _user(db, f"onboarding-no-{step}@example.com")

    response = _confirm(client, headers, step, {"confirm_absence": True})

    assert response.status_code == 200
    confirmed = next(item for item in response.json()["steps"] if item["key"] == step)
    assert confirmed["completed"] is True
    row = db.scalar(
        select(OnboardingProgress).where(
            OnboardingProgress.user_id == user.id,
            OnboardingProgress.step_key == step,
        )
    )
    assert row is not None and row.is_confirmed and row.confirmed_at is not None


def test_absence_cannot_be_confirmed_when_expenses_exist(client, db):
    user, headers = _user(db, "onboarding-expenses-present@example.com")
    db.add(FixedExpense(user_id=user.id, label="Rent", amount=Decimal("1")))
    db.flush()

    response = _confirm(client, headers, "expenses", {"confirm_absence": True})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ONBOARDING_STEP_HAS_DATA"


def test_adding_expense_invalidates_explicit_absence(client, db):
    user, headers = _user(db, "onboarding-expense-after-absence@example.com")
    assert (
        _confirm(client, headers, "expenses", {"confirm_absence": True}).status_code
        == 200
    )

    db.add(FixedExpense(user_id=user.id, label="Rent", amount=Decimal("700.000")))
    db.flush()
    response = client.get(PROGRESS_URL, headers=headers)

    assert response.status_code == 200
    expenses = next(
        item for item in response.json()["steps"] if item["key"] == "expenses"
    )
    assert expenses["completed"] is False
    row = db.scalar(
        select(OnboardingProgress).where(
            OnboardingProgress.user_id == user.id,
            OnboardingProgress.step_key == "expenses",
        )
    )
    assert row.is_confirmed is False and row.confirmed_at is None


def test_source_data_change_invalidates_confirmation_and_setup_flag(client, db):
    user, headers = _user(
        db, "onboarding-invalidated@example.com", profile_complete=True
    )
    confirmed = _confirm(client, headers, "profile")
    assert confirmed.status_code == 200
    assert confirmed.json()["steps"][0]["completed"] is True

    user.city = "Sfax"
    db.flush()
    response = client.get(PROGRESS_URL, headers=headers)

    assert response.status_code == 200
    assert response.json()["steps"][0]["completed"] is False
    assert response.json()["next_step"] == "profile"
    row = db.scalar(
        select(OnboardingProgress).where(
            OnboardingProgress.user_id == user.id,
            OnboardingProgress.step_key == "profile",
        )
    )
    assert row.is_confirmed is False
    assert row.confirmed_at is None
    assert db.get(User, user.id).setup_completed is False


def test_preferences_change_invalidates_preference_confirmation(client, db):
    user, headers = _user(db, "onboarding-preferences-invalidated@example.com")
    category = Category(name="Onboarding category to change")
    db.add(category)
    db.flush()
    user.categories = [category]
    db.flush()
    assert _confirm(client, headers, "preferences").status_code == 200

    update = client.put(
        "/api/v1/preferences",
        headers=headers,
        json={"categories": [], "wanted_products": []},
    )

    assert update.status_code == 200
    row = db.scalar(
        select(OnboardingProgress).where(
            OnboardingProgress.user_id == user.id,
            OnboardingProgress.step_key == "preferences",
        )
    )
    assert row.is_confirmed is False
    assert db.get(User, user.id).setup_completed is False


def test_confirmation_survives_a_new_database_session():
    email = f"onboarding-reconnect-{uuid4()}@example.com"
    with SessionLocal() as db:
        user = User(
            email=email,
            password_hash="test-password-hash",
            full_name="Persistent User",
            city="Tunis",
            status=UserStatus.EMPLOYEE,
        )
        db.add(user)
        db.commit()
        user_id = user.id
        headers = {"Authorization": f"Bearer {create_access_token(user_id)}"}

    def new_session():
        with SessionLocal() as session:
            yield session

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = new_session
    try:
        with TestClient(app) as first_client:
            confirmed = _confirm(first_client, headers, "profile")
            assert confirmed.status_code == 200
        with TestClient(app) as reconnected_client:
            progress = reconnected_client.get(PROGRESS_URL, headers=headers)
            assert progress.status_code == 200
            assert progress.json()["steps"][0] == {
                "key": "profile",
                "label": "Complete profile",
                "completed": True,
            }
    finally:
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override
        with SessionLocal() as cleanup_db:
            persisted_user = cleanup_db.get(User, user_id)
            if persisted_user is not None:
                cleanup_db.delete(persisted_user)
                cleanup_db.commit()


def test_progress_is_isolated_between_users(client, db):
    first, first_headers = _user(
        db, "onboarding-first@example.com", profile_complete=True
    )
    _, second_headers = _user(db, "onboarding-second@example.com")
    assert _confirm(client, first_headers, "profile").status_code == 200

    first_progress = client.get(PROGRESS_URL, headers=first_headers).json()
    second_progress = client.get(PROGRESS_URL, headers=second_headers).json()

    assert first_progress["steps"][0]["completed"] is True
    assert second_progress["steps"][0]["completed"] is False
    assert (
        db.scalar(
            select(OnboardingProgress.user_id).where(
                OnboardingProgress.step_key == "profile"
            )
        )
        == first.id
    )


@pytest.mark.parametrize("method", ["get", "post"])
def test_progress_requires_authentication(client, method):
    if method == "get":
        response = client.get(PROGRESS_URL)
    else:
        response = client.post(f"{PROGRESS_URL}/profile/confirm")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "NOT_AUTHENTICATED"


def test_save_profile(client):
    registration = _register(client, "profile@example.com")
    assert registration.status_code == 201, registration.text

    headers = _bearer(registration.json()["access_token"])

    response = client.put(
        "/api/v1/profile",
        headers=headers,
        json={
            "full_name": "Ali",
            "city": "Tunis",
            "phone": "22123456",
            "status": "student",
        },
    )

    assert response.status_code == 200, response.text

    progress = client.get(
        "/api/v1/onboarding/progress",
        headers=headers,
    )

    assert progress.status_code == 200
    assert progress.json()["steps"][0]["completed"] is False
    assert _confirm(client, headers, "profile").status_code == 200


def test_profile_setup_endpoint_invalidates_profile_confirmation(client, db):
    user, headers = _user(
        db, "profile-edit-invalidates@example.com", profile_complete=True
    )
    assert _confirm(client, headers, "profile").status_code == 200

    response = client.put(
        "/api/v1/profile",
        headers=headers,
        json={"full_name": "Updated User", "city": "Sfax", "status": "student"},
    )

    assert response.status_code == 200
    progress = client.get(PROGRESS_URL, headers=headers).json()
    assert progress["steps"][0]["completed"] is False
    row = db.scalar(
        select(OnboardingProgress).where(
            OnboardingProgress.user_id == user.id,
            OnboardingProgress.step_key == "profile",
        )
    )
    assert row.is_confirmed is False


def test_save_finances(client):
    registration = _register(client, "finances@example.com")
    assert registration.status_code == 201, registration.text

    headers = _bearer(registration.json()["access_token"])

    response = client.put(
        "/api/v1/finances",
        headers=headers,
        json={
            "incomes": [{"label": "Salary", "amount": 1500}],
            "expenses": [{"label": "Rent", "amount": 400}],
            "instalments": [],
        },
    )

    assert response.status_code == 200, response.text

    progress = client.get(
        "/api/v1/onboarding/progress",
        headers=headers,
    )

    assert progress.status_code == 200
    assert progress.json()["steps"][1]["completed"] is False
    assert _confirm(client, headers, "income").status_code == 200
    progress = client.get("/api/v1/onboarding/progress", headers=headers)
    assert progress.json()["steps"][1]["completed"] is True


def test_save_budget(client):
    registration = _register(client, "budget@example.com")
    assert registration.status_code == 201, registration.text

    headers = _bearer(registration.json()["access_token"])

    response = client.put(
        "/api/v1/budget",
        headers=headers,
        json={
            "starting_balance": 1000,
            "payday_amount": 1500,
            "payday_day": 1,
            "savings": 200,
            "monthly_purchase_limit": 500,
            "max_instalment": 300,
            "payment_methods": ["cash", "card"],
        },
    )

    assert response.status_code == 200, response.text

    progress = client.get(
        "/api/v1/onboarding/progress",
        headers=headers,
    )

    assert progress.status_code == 200
    assert progress.json()["steps"][2]["completed"] is False
    assert _confirm(client, headers, "budget").status_code == 200
    progress = client.get("/api/v1/onboarding/progress", headers=headers)
    assert progress.json()["steps"][2]["completed"] is True


def test_setup_endpoints_require_authentication(client):
    profile = client.put(
        "/api/v1/profile",
        json={
            "full_name": "Ali",
            "city": "Tunis",
            "phone": None,
            "status": "student",
        },
    )

    finances = client.put(
        "/api/v1/finances",
        json={"incomes": [{"label": "Salary", "amount": 1500}]},
    )

    budget = client.put(
        "/api/v1/budget",
        json={
            "starting_balance": 1000,
            "payday_amount": 1500,
            "payday_day": 1,
            "savings": 200,
            "monthly_purchase_limit": 500,
            "max_instalment": 300,
            "payment_methods": [],
        },
    )

    assert profile.status_code == 401
    assert finances.status_code == 401
    assert budget.status_code == 401
