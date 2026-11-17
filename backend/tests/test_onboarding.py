"""Setup (onboarding) state: GET /api/v1/me/onboarding, skip, finish, and the
saves of the four wizard screens. Each test is one thing a user can do."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.security import create_access_token
from app.models.catalog import Shop
from app.models.enums import UserStatus
from app.models.profile import Budget, Category, Income, Instalment
from app.models.user import User
from app.routers.setup import (
    InstalmentIn,
    instalment_from_months_left,
    months_left,
)

STATE_URL = "/api/v1/me/onboarding"

PROFILE = {"full_name": "Samir Loussif", "city": "Tunis", "status": "student"}
FINANCES = {
    "incomes": [{"label": "Salary", "amount": "1500"}],
    "expenses": [{"label": "Rent", "amount": "400"}],
    "instalments": [],
    "salary_day": 27,
}
BUDGET = {
    "starting_balance": "600",
    "payday_amount": "800",
    "payday_day": 27,
    "savings": "150",
    "monthly_purchase_limit": "250",
    "max_instalment": "200",
    "payment_methods": ["card"],
}


# ── helpers ─────────────────────────────────────────────────────────────────


def _user(db, email: str, *, profile: bool = False) -> tuple[User, dict[str, str]]:
    user = User(
        email=email,
        password_hash="test-password-hash",
        full_name="Test User" if profile else None,
        city="Tunis" if profile else None,
        status=UserStatus.STUDENT if profile else None,
    )
    db.add(user)
    db.flush()
    return user, {"Authorization": f"Bearer {create_access_token(user.id)}"}


@pytest.fixture
def catalog(db):
    category = Category(name="Setup Test Laptops")
    shop = Shop(name="Setup Shop", slug="setup-shop", base_url="https://setup.test", domain="setup.test")
    closed = Shop(
        name="Setup Closed",
        slug="setup-closed",
        base_url="https://closed.setup.test",
        domain="closed.setup.test",
        is_active=False,
    )
    db.add_all([category, shop, closed])
    db.flush()
    return {"category": category.id, "shop": shop.id, "closed": closed}


def _shopping(catalog, **overrides) -> dict:
    body = {
        "categories": [catalog["category"]],
        "wanted_products": [{"label": "Laptop for coding", "price_max": "2500"}],
        "shop_ids": [catalog["shop"]],
        "past_purchases": [],
    }
    body.update(overrides)
    return body


def _state(client, headers) -> dict:
    response = client.get(STATE_URL, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _status(state: dict) -> dict[str, str]:
    return {section["key"]: section["status"] for section in state["sections"]}


def _fill_all(client, headers, catalog) -> None:
    assert client.put("/api/v1/profile", headers=headers, json=PROFILE).status_code == 200
    assert client.put("/api/v1/finances", headers=headers, json=FINANCES).status_code == 200
    assert client.put("/api/v1/budget", headers=headers, json=BUDGET).status_code == 200
    assert client.put("/api/v1/me/shopping", headers=headers, json=_shopping(catalog)).status_code == 200


# ── a new account ───────────────────────────────────────────────────────────


def test_new_account_has_nothing_done_and_must_start_with_the_profile(client, db):
    _, headers = _user(db, "setup-new@example.com")

    state = _state(client, headers)

    assert _status(state) == {
        "profile": "not_started",
        "money": "not_started",
        "budget": "not_started",
        "shopping": "not_started",
    }
    assert [s["skippable"] for s in state["sections"]] == [False, True, True, True]
    assert state["completed"] == 0 and state["total"] == 4 and state["percentage"] == 0
    assert state["is_complete"] is False
    assert state["next_section"] == "profile"
    assert state["finished_at"] is None
    assert state["readiness"] == {
        "can_scan": False,
        "missing_for_scan": ["profile", "shopping"],
        "has_verdicts": False,
        "missing_for_verdicts": ["money", "budget"],
    }


def test_registering_gives_an_unfinished_setup(client):
    response = client.post(
        "/api/v1/auth/register", json={"email": "setup-register@example.com", "password": "correct-horse"}
    )
    assert response.status_code == 201, response.text
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}

    state = _state(client, headers)

    assert state["finished_at"] is None
    assert state["next_section"] == "profile"


# ── filling every screen ────────────────────────────────────────────────────


def test_filling_every_screen_completes_the_setup_without_any_confirm_call(client, db, catalog):
    user, headers = _user(db, "setup-all@example.com")

    _fill_all(client, headers, catalog)
    state = _state(client, headers)

    assert set(_status(state).values()) == {"complete"}
    assert state["is_complete"] is True and state["percentage"] == 100
    assert state["next_section"] is None
    assert state["readiness"]["can_scan"] is True
    assert state["readiness"]["has_verdicts"] is True
    assert user.setup_completed is True


def test_saving_a_screen_twice_with_the_same_data_keeps_it_complete(client, db, catalog):
    _, headers = _user(db, "setup-resave@example.com")
    _fill_all(client, headers, catalog)

    # Each save deletes and re-inserts rows: completion must not depend on row ids.
    assert client.put("/api/v1/finances", headers=headers, json=FINANCES).status_code == 200
    assert client.put("/api/v1/me/shopping", headers=headers, json=_shopping(catalog)).status_code == 200

    assert _state(client, headers)["is_complete"] is True


@pytest.mark.parametrize(
    "missing",
    [
        {"full_name": None},
        {"city": "  "},
        {"status": None},
    ],
)
def test_profile_needs_name_city_and_status(client, db, missing):
    user, headers = _user(db, f"setup-profile-{sorted(missing)[0]}@example.com", profile=True)
    for key, value in missing.items():
        setattr(user, key, value)
    db.flush()

    assert _status(_state(client, headers))["profile"] == "incomplete"


def test_income_of_zero_completes_the_money_screen(client, db):
    # A student without income still has a money screen to save.
    _, headers = _user(db, "setup-zero-income@example.com", profile=True)
    body = {**FINANCES, "incomes": [{"label": "Salary", "amount": "0"}]}

    assert client.put("/api/v1/finances", headers=headers, json=body).status_code == 200

    assert _status(_state(client, headers))["money"] == "complete"


def test_money_screen_with_no_expenses_or_instalments_is_complete(client, db):
    _, headers = _user(db, "setup-no-expenses@example.com", profile=True)
    body = {**FINANCES, "expenses": [], "instalments": []}

    assert client.put("/api/v1/finances", headers=headers, json=body).status_code == 200

    assert _status(_state(client, headers))["money"] == "complete"


def test_payday_amount_of_zero_completes_the_budget_screen(client, db):
    _, headers = _user(db, "setup-no-salary@example.com", profile=True)
    body = {**BUDGET, "payday_amount": "0", "savings": "100"}

    assert client.put("/api/v1/budget", headers=headers, json=body).status_code == 200

    assert _status(_state(client, headers))["budget"] == "complete"


# ── the salary day on the money screen (no fake budget) ─────────────────────


def test_money_screen_stores_the_salary_day_without_inventing_a_budget(client, db):
    user, headers = _user(db, "setup-salary-day@example.com", profile=True)

    assert client.put("/api/v1/finances", headers=headers, json=FINANCES).status_code == 200

    budget = db.scalar(select(Budget).where(Budget.user_id == user.id))
    assert budget is not None and budget.payday_day == 27
    # Limits are entered on the budget screen only: no defaults (no 0 limit).
    assert budget.monthly_purchase_limit is None
    assert budget.max_instalment is None
    state = _state(client, headers)
    assert _status(state)["budget"] == "incomplete"
    assert state["readiness"]["has_verdicts"] is False


def test_money_screen_keeps_a_saved_budget_untouched(client, db):
    user, headers = _user(db, "setup-keep-budget@example.com", profile=True)
    assert client.put("/api/v1/budget", headers=headers, json=BUDGET).status_code == 200

    body = {**FINANCES, "salary_day": 5}
    assert client.put("/api/v1/finances", headers=headers, json=body).status_code == 200

    budget = db.scalar(select(Budget).where(Budget.user_id == user.id))
    assert budget.payday_day == 5
    assert budget.monthly_purchase_limit == Decimal("250")
    assert budget.max_instalment == Decimal("200")
    assert budget.starting_balance == Decimal("600")


def test_partial_budget_update_through_financial_profile_keeps_other_fields(client, db):
    user, headers = _user(db, "setup-partial-budget@example.com", profile=True)
    assert client.put("/api/v1/budget", headers=headers, json=BUDGET).status_code == 200

    response = client.put(
        "/api/v1/me/financial-profile", headers=headers, json={"budget": {"savings": 50}}
    )

    assert response.status_code == 200, response.text
    budget = db.scalar(select(Budget).where(Budget.user_id == user.id))
    assert budget.savings == Decimal("50")
    assert budget.monthly_purchase_limit == Decimal("250")
    assert budget.payday_amount == Decimal("800")


# ── instalments: months left and payment day ────────────────────────────────


@pytest.mark.parametrize(
    ("today", "debit_day", "left", "months_count"),
    [
        (date(2026, 11, 17), 25, 6, 6),  # this month's payment is still to come
        (date(2026, 11, 17), 5, 6, 7),  # this month's payment is already taken
        (date(2026, 11, 17), 17, 1, 1),  # taken today? not yet (day not passed)
        (date(2026, 2, 28), 31, 3, 3),  # day 31 is February's last day: today
        (date(2026, 4, 30), 31, 2, 2),  # day 31 is April's 30th: today
    ],
)
def test_instalment_months_left_round_trip(today, debit_day, left, months_count):
    item = InstalmentIn(label="Phone", monthly_amount=Decimal("120"), debit_day=debit_day, months_left=left)

    stored = instalment_from_months_left(item, today)
    instalment = Instalment(
        label=stored["label"],
        monthly_amount=stored["monthly_amount"],
        debit_day=stored["debit_day"],
        months_count=stored["months_count"],
        start_date=stored["start_date"],
    )

    assert stored["start_date"] == today.replace(day=1)
    assert stored["months_count"] == months_count
    assert months_left(instalment, today) == left


def test_instalment_months_left_goes_down_each_month():
    item = InstalmentIn(label="Phone", monthly_amount=Decimal("120"), debit_day=5, months_left=3)
    stored = instalment_from_months_left(item, date(2026, 11, 17))
    instalment = Instalment(**stored)

    assert months_left(instalment, date(2026, 12, 1)) == 3  # December's payment not taken yet
    assert months_left(instalment, date(2026, 12, 10)) == 2
    assert months_left(instalment, date(2027, 2, 10)) == 0  # last one taken in February


def test_finances_save_and_read_instalments_by_months_left(client, db):
    user, headers = _user(db, "setup-instalments@example.com", profile=True)
    body = {
        **FINANCES,
        "instalments": [{"label": "Phone", "monthly_amount": "120", "debit_day": 28, "months_left": 6}],
    }

    assert client.put("/api/v1/finances", headers=headers, json=body).status_code == 200
    saved = client.get("/api/v1/finances", headers=headers).json()

    assert saved["salary_day"] == 27
    assert saved["instalments"] == [
        {"label": "Phone", "monthly_amount": "120.000", "debit_day": 28, "months_left": 6}
    ]


def test_finished_instalments_are_not_returned(client, db):
    user, headers = _user(db, "setup-finished-instalment@example.com", profile=True)
    db.add(Income(user_id=user.id, label="Salary", amount=Decimal("1000")))
    db.add(
        Instalment(
            user_id=user.id,
            label="Old TV",
            monthly_amount=Decimal("50"),
            debit_day=1,
            months_count=2,
            start_date=date(2020, 1, 1),
        )
    )
    db.flush()

    assert client.get("/api/v1/finances", headers=headers).json()["instalments"] == []


@pytest.mark.parametrize(
    "instalment",
    [
        {"label": "Phone", "monthly_amount": "0", "debit_day": 5, "months_left": 3},
        {"label": "Phone", "monthly_amount": "120", "debit_day": 32, "months_left": 3},
        {"label": "Phone", "monthly_amount": "120", "debit_day": 5, "months_left": 0},
        {"label": " ", "monthly_amount": "120", "debit_day": 5, "months_left": 3},
    ],
)
def test_invalid_instalments_are_rejected(client, db, instalment):
    _, headers = _user(db, f"setup-bad-instalment-{instalment['debit_day']}-{instalment['months_left']}@example.com")

    response = client.put(
        "/api/v1/finances", headers=headers, json={**FINANCES, "instalments": [instalment]}
    )

    assert response.status_code == 422


# ── the shopping screen ─────────────────────────────────────────────────────


def test_shopping_needs_a_category_and_an_active_shop(client, db, catalog):
    _, headers = _user(db, "setup-shopping-rule@example.com", profile=True)

    no_shop = _shopping(catalog, shop_ids=[])
    assert client.put("/api/v1/me/shopping", headers=headers, json=no_shop).status_code == 200
    assert _status(_state(client, headers))["shopping"] == "incomplete"

    assert client.put("/api/v1/me/shopping", headers=headers, json=_shopping(catalog)).status_code == 200
    assert _status(_state(client, headers))["shopping"] == "complete"


def test_wanted_products_are_optional(client, db, catalog):
    _, headers = _user(db, "setup-no-wanted@example.com", profile=True)

    body = _shopping(catalog, wanted_products=[])
    assert client.put("/api/v1/me/shopping", headers=headers, json=body).status_code == 200

    assert _status(_state(client, headers))["shopping"] == "complete"


def test_shopping_save_is_all_or_nothing(client, db, catalog):
    _, headers = _user(db, "setup-shopping-atomic@example.com", profile=True)
    assert client.put("/api/v1/me/shopping", headers=headers, json=_shopping(catalog)).status_code == 200

    # An inactive shop makes the whole save fail: categories must not change either.
    other = Category(name="Setup Test Phones")
    db.add(other)
    db.flush()
    bad = _shopping(catalog, categories=[other.id], shop_ids=[catalog["closed"].id])
    response = client.put("/api/v1/me/shopping", headers=headers, json=bad)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "SHOP_NOT_SUPPORTED"
    saved = client.get("/api/v1/preferences", headers=headers).json()
    assert [c["id"] for c in saved["categories"]] == [catalog["category"]]
    assert client.get("/api/v1/me/shops", headers=headers).json()["shop_ids"] == [catalog["shop"]]


def test_the_user_can_add_categories_that_are_not_in_the_list(client, db, catalog):
    _, headers = _user(db, "setup-new-category@example.com", profile=True)

    body = _shopping(catalog, new_categories=["  Gaming   chairs ", "gaming chairs", "Setup Test Cameras"])
    assert client.put("/api/v1/me/shopping", headers=headers, json=body).status_code == 200

    saved = client.get("/api/v1/preferences", headers=headers).json()["categories"]
    names = sorted(c["name"] for c in saved)
    assert "Gaming chairs" in names and "Setup Test Cameras" in names
    assert names.count("Gaming chairs") == 1  # repeats (any case, extra spaces) are one category
    assert catalog["category"] in [c["id"] for c in saved]

    # Typing an existing name in another case reuses it instead of creating a twin.
    again = _shopping(catalog, new_categories=["GAMING CHAIRS"])
    assert client.put("/api/v1/me/shopping", headers=headers, json=again).status_code == 200
    all_names = [c["name"].lower() for c in client.get("/api/v1/catalog/categories").json()]
    assert all_names.count("gaming chairs") == 1


@pytest.mark.parametrize("names", [["a"], ["x" * 61], [f"Setup Test Extra {n}" for n in range(11)]])
def test_bad_new_categories_save_nothing(client, db, catalog, names):
    _, headers = _user(db, f"setup-bad-new-category-{len(names)}-{len(names[0])}@example.com", profile=True)

    response = client.put(
        "/api/v1/me/shopping", headers=headers, json=_shopping(catalog, new_categories=names)
    )

    assert response.status_code == 422
    assert client.get("/api/v1/preferences", headers=headers).json()["categories"] == []


def test_a_shop_closed_later_makes_shopping_incomplete(client, db, catalog):
    _, headers = _user(db, "setup-shop-closed@example.com", profile=True)
    assert client.put("/api/v1/me/shopping", headers=headers, json=_shopping(catalog)).status_code == 200

    db.get(Shop, catalog["shop"]).is_active = False
    db.flush()

    state = _state(client, headers)
    assert _status(state)["shopping"] == "incomplete"
    assert state["readiness"]["can_scan"] is False


# ── skip ────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("section", ["money", "budget", "shopping"])
def test_skipping_a_screen_is_remembered(client, db, section):
    user, headers = _user(db, f"setup-skip-{section}@example.com", profile=True)

    response = client.post(f"{STATE_URL}/{section}/skip", headers=headers)

    assert response.status_code == 200, response.text
    assert _status(response.json())[section] == "skipped"
    assert user.onboarding_skipped == [section]
    # Skipping twice does not duplicate it.
    client.post(f"{STATE_URL}/{section}/skip", headers=headers)
    assert user.onboarding_skipped == [section]


def test_the_profile_cannot_be_skipped(client, db):
    _, headers = _user(db, "setup-skip-profile@example.com")

    response = client.post(f"{STATE_URL}/profile/skip", headers=headers)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "SECTION_NOT_SKIPPABLE"


def test_unknown_section_is_rejected(client, db):
    _, headers = _user(db, "setup-skip-unknown@example.com")

    assert client.post(f"{STATE_URL}/wallet/skip", headers=headers).status_code == 422


def test_completing_a_skipped_screen_shows_it_complete(client, db):
    _, headers = _user(db, "setup-skip-then-fill@example.com", profile=True)
    client.post(f"{STATE_URL}/budget/skip", headers=headers)

    assert client.put("/api/v1/budget", headers=headers, json=BUDGET).status_code == 200

    assert _status(_state(client, headers))["budget"] == "complete"


# ── finish ──────────────────────────────────────────────────────────────────


def test_finishing_after_skipping_everything_but_the_profile(client, db):
    user, headers = _user(db, "setup-finish-skipped@example.com", profile=True)
    for section in ("money", "budget", "shopping"):
        client.post(f"{STATE_URL}/{section}/skip", headers=headers)

    response = client.post(f"{STATE_URL}/finish", headers=headers)

    assert response.status_code == 200, response.text
    state = response.json()
    assert state["finished_at"] is not None
    assert state["is_complete"] is False
    assert state["next_section"] == "money"
    assert state["readiness"]["can_scan"] is False
    assert user.setup_completed is False


def test_finishing_needs_the_profile(client, db):
    user, headers = _user(db, "setup-finish-no-profile@example.com")

    response = client.post(f"{STATE_URL}/finish", headers=headers)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "PROFILE_REQUIRED"
    assert user.onboarding_finished_at is None


def test_finishing_twice_keeps_the_first_date(client, db):
    _, headers = _user(db, "setup-finish-twice@example.com", profile=True)

    first = client.post(f"{STATE_URL}/finish", headers=headers).json()["finished_at"]
    second = client.post(f"{STATE_URL}/finish", headers=headers).json()["finished_at"]

    assert first == second


def test_removing_data_after_finishing_reopens_the_section_but_not_the_wizard(client, db, catalog):
    user, headers = _user(db, "setup-reopen@example.com")
    _fill_all(client, headers, catalog)
    client.post(f"{STATE_URL}/finish", headers=headers)

    response = client.put(
        "/api/v1/me/financial-profile", headers=headers, json={"incomes": []}
    )

    assert response.status_code == 200
    state = _state(client, headers)
    assert _status(state)["money"] == "incomplete"
    assert state["readiness"]["has_verdicts"] is False
    assert state["finished_at"] is not None
    assert user.setup_completed is False


# ── reading never writes, users never see each other ────────────────────────


def test_reading_the_state_does_not_write(client, db, catalog):
    user, headers = _user(db, "setup-read-only@example.com")
    _fill_all(client, headers, catalog)
    user.setup_completed = False  # out of step on purpose
    db.flush()

    _state(client, headers)

    assert user.setup_completed is False


def test_two_accounts_have_separate_states(client, db, catalog):
    _, first = _user(db, "setup-first@example.com", profile=True)
    _, second = _user(db, "setup-second@example.com")
    client.post(f"{STATE_URL}/money/skip", headers=first)
    client.post(f"{STATE_URL}/finish", headers=first)

    second_state = _state(client, second)

    assert second_state["finished_at"] is None
    assert _status(second_state) == {
        "profile": "not_started",
        "money": "not_started",
        "budget": "not_started",
        "shopping": "not_started",
    }


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", STATE_URL),
        ("post", f"{STATE_URL}/money/skip"),
        ("post", f"{STATE_URL}/finish"),
        ("put", "/api/v1/me/shopping"),
        ("put", "/api/v1/profile"),
        ("put", "/api/v1/finances"),
        ("put", "/api/v1/budget"),
    ],
)
def test_setup_endpoints_require_authentication(client, method, path):
    call = getattr(client, method)
    response = call(path) if method == "get" else call(path, json={})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "NOT_AUTHENTICATED"


# ── the first scan needs the profile and the shopping screen ────────────────


def test_scan_is_refused_until_shopping_is_set(client, db, catalog):
    _, headers = _user(db, "setup-scan-refused@example.com", profile=True)

    response = client.post("/api/v1/jobs/first-scrape", headers=headers)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "SETUP_INCOMPLETE"
    assert "shopping" in response.json()["error"]["message"]


def test_scan_uses_the_users_shops_only(client, db, catalog):
    _, headers = _user(db, "setup-scan-shops@example.com", profile=True)
    other = Shop(name="Not picked", slug="setup-not-picked", base_url="https://np.test", domain="np.test")
    db.add(other)
    db.flush()
    assert client.put("/api/v1/me/shopping", headers=headers, json=_shopping(catalog)).status_code == 200

    response = client.post("/api/v1/jobs/first-scrape", headers=headers)

    assert response.status_code == 201, response.text
    job = client.get(f"/api/v1/jobs/{response.json()['id']}", headers=headers).json()
    assert [task["shop_id"] for task in job["shop_tasks"]] == [catalog["shop"]]


def test_scan_without_budget_is_allowed(client, db, catalog):
    # The scan runs; the results come without verdicts until the budget is set.
    _, headers = _user(db, "setup-scan-no-budget@example.com", profile=True)
    assert client.put("/api/v1/me/shopping", headers=headers, json=_shopping(catalog)).status_code == 200

    assert client.post("/api/v1/jobs/first-scrape", headers=headers).status_code == 201
