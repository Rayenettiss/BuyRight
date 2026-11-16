from app.services.onboarding import OnboardingFacts, compute_progress


def facts(**kw):
    base = dict(
        full_name=None,
        city=None,
        status=None,
        income_count=0,
        has_budget=False,
        category_count=0,
        wanted_count=0,
    )
    base.update(kw)
    return OnboardingFacts(**base)


def test_new_account_is_at_zero():
    p = compute_progress(facts())

    assert p.completed_steps == 0 and p.percentage == 0
    assert p.next_step == "profile" and not p.is_complete


def test_profile_needs_name_city_status():
    assert not compute_progress(facts(full_name="Ali", city="Tunis")).steps[0].completed

    p = compute_progress(facts(full_name="Ali", city="Tunis", status="student"))

    assert p.steps[0].completed
    assert p.next_step == "incomes_expenses"


def test_blank_name_does_not_count():
    assert (
        not compute_progress(facts(full_name="   ", city="Tunis", status="student"))
        .steps[0]
        .completed
    )


def test_shopping_needs_category_and_wanted_product():
    assert not compute_progress(facts(category_count=1)).steps[3].completed

    assert compute_progress(facts(category_count=1, wanted_count=1)).steps[3].completed


def test_everything_done_is_100_percent():
    p = compute_progress(
        facts(
            full_name="Ali",
            city="Tunis",
            status="student",
            income_count=1,
            has_budget=True,
            category_count=2,
            wanted_count=1,
        )
    )

    assert p.percentage == 100
    assert p.is_complete
    assert p.next_step is None


def test_requires_auth(client):
    response = client.get("/api/v1/onboarding/progress")

    assert response.status_code == 401


def _register(client, email="onboarding@example.com"):
    return client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "correct-horse"},
    )


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_new_user_onboarding_progress(client):
    registration = _register(client)

    assert registration.status_code == 201, registration.text

    tokens = registration.json()

    response = client.get(
        "/api/v1/onboarding/progress",
        headers=_bearer(tokens["access_token"]),
    )

    assert response.status_code == 200, response.text

    body = response.json()

    assert body["completed_steps"] == 0
    assert body["next_step"] == "profile"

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
    assert progress.json()["steps"][0]["completed"] is True


def test_save_finances(client):
    registration = _register(client, "finances@example.com")
    assert registration.status_code == 201, registration.text

    headers = _bearer(registration.json()["access_token"])

    response = client.put(
        "/api/v1/finances",
        headers=headers,
        json={
            "incomes": [
                {"label": "Salary", "amount": 1500}
            ],
            "expenses": [
                {"label": "Rent", "amount": 400}
            ],
            "instalments": [],
        },
    )

    assert response.status_code == 200, response.text

    progress = client.get(
        "/api/v1/onboarding/progress",
        headers=headers,
    )

    assert progress.status_code == 200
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
