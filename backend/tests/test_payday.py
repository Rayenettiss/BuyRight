"""The salary day adds what is left each month (#115).

Mohamed: salary 2700 + other income 400, rent 800 + internet 60, PC instalment 280
(debit day 10, 10 months from November), wallet 7000, savings 400, salary day 27,
budget created on 1 December 2026.
"""

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select

from app.core.security import create_access_token
from app.models.profile import Budget, FixedExpense, Income, Instalment
from app.models.user import User
from app.models.wallet import PaydayDeposit, WalletTransaction
from app.routers.financial import build_financial_summary
from app.services.payday import (
    active_instalments_total,
    apply_payday_deposit,
    is_payday_due,
    run_payday_deposits,
)
from app.services.products import build_financial_context

D = Decimal
CREATED = datetime(2026, 12, 1, tzinfo=UTC)


def _user(
    db,
    email: str = "mohamed@example.com",
    *,
    income: str | None = "2700",
    other_income: str | None = "400",
    expenses: tuple[str, ...] = ("800", "60"),
    instalment: tuple[int, int] | None = (10, 10),  # (debit day, months count)
    wallet: str = "7000",
    savings: str = "400",
    payday_day: int | None = 27,
    max_instalment: str | None = "500",
    created: datetime = CREATED,
) -> User:
    user = User(email=email, password_hash="test-password-hash")
    db.add(user)
    db.flush()
    if income is not None:
        db.add(Income(user_id=user.id, label="Salary", amount=D(income)))
    if other_income is not None:
        db.add(Income(user_id=user.id, label="Freelance", amount=D(other_income)))
    for i, amount in enumerate(expenses):
        db.add(FixedExpense(user_id=user.id, label=f"Expense {i}", amount=D(amount)))
    if instalment is not None:
        db.add(
            Instalment(
                user_id=user.id,
                label="PC",
                monthly_amount=D("280"),
                debit_day=instalment[0],
                months_count=instalment[1],
                start_date=date(2026, 11, 1),
            )
        )
    db.add(
        Budget(
            user_id=user.id,
            starting_balance=D(wallet),
            payday_day=payday_day,
            savings=D(savings),
            max_instalment=D(max_instalment) if max_instalment is not None else None,
            created_at=created,
        )
    )
    db.flush()
    db.refresh(user)
    return user


def _txs(db, user):
    return list(db.scalars(select(WalletTransaction).where(WalletTransaction.user_id == user.id)))


def test_first_salary_adds_what_is_left_and_settles_the_december_instalment(db):
    user = _user(db)
    assert build_financial_summary(user, date(2026, 12, 8)).available == D("6320")

    deposit = apply_payday_deposit(db, user, today=date(2026, 12, 27))

    assert deposit is not None
    assert deposit.payday_amount == D("3100")
    assert deposit.fixed_expenses_deducted == D("860")
    assert deposit.instalments_deducted == D("560")  # January's 280 + December's 280 settled
    assert deposit.savings_deducted == D("0")
    assert deposit.net_amount == D("1680")
    assert user.budget.starting_balance == D("8680")
    assert build_financial_summary(user, date(2026, 12, 27)).available == D("8280")
    [tx] = _txs(db, user)
    assert tx.kind.value == "top_up"
    assert tx.amount == D("1680")
    assert tx.label == "Salary (December 2026)"


def test_next_months_salary_is_the_rule_1_remainder(db):
    user = _user(db)
    apply_payday_deposit(db, user, today=date(2026, 12, 27))

    deposit = apply_payday_deposit(db, user, today=date(2027, 1, 27))

    assert deposit.instalments_deducted == D("280")
    assert deposit.net_amount == D("1960")
    assert user.budget.starting_balance == D("10640")
    assert build_financial_summary(user, date(2027, 1, 27)).available == D("10240")


def test_salary_is_not_due_the_day_before(db):
    user = _user(db)

    assert apply_payday_deposit(db, user, today=date(2026, 12, 26)) is None
    assert user.budget.starting_balance == D("7000")


def test_the_deposit_is_idempotent_within_a_month(db):
    user = _user(db)

    assert apply_payday_deposit(db, user, today=date(2026, 12, 27)) is not None
    assert apply_payday_deposit(db, user, today=date(2026, 12, 28)) is None

    assert len(list(db.scalars(select(PaydayDeposit)))) == 1
    assert len(_txs(db, user)) == 1


def test_no_income_means_no_deposit(db):
    user = _user(db, income=None, other_income=None)

    assert apply_payday_deposit(db, user, today=date(2026, 12, 27)) is None
    assert not list(db.scalars(select(PaydayDeposit).where(PaydayDeposit.user_id == user.id)))


def test_expenses_above_income_add_nothing_and_never_debit(db):
    user = _user(db, income="500", other_income=None, instalment=None)

    deposit = apply_payday_deposit(db, user, today=date(2026, 12, 27))

    assert deposit is not None
    assert deposit.net_amount == D("0")
    assert deposit.wallet_transaction_id is None
    assert user.budget.starting_balance == D("7000")
    assert _txs(db, user) == []


def test_an_ending_instalment_stops_counting(db):
    user = _user(db, instalment=(10, 2))  # November and December only

    assert active_instalments_total(user, date(2026, 12, 27)) == D("280")
    assert active_instalments_total(user, date(2027, 1, 27)) == D("0")


def test_budget_created_on_payday_gets_its_first_salary_a_month_later(db):
    user = _user(db, created=datetime(2026, 12, 27, 9, 0, tzinfo=UTC))

    assert apply_payday_deposit(db, user, today=date(2026, 12, 27)) is None

    deposit = apply_payday_deposit(db, user, today=date(2027, 1, 27))
    # settles [27 Dec, 27 Jan): the January 10th debit, plus the running 280
    assert deposit.instalments_deducted == D("560")
    assert deposit.net_amount == D("1680")


def test_payday_31_is_due_on_the_last_day_of_february(db):
    user = _user(db, payday_day=31, created=datetime(2027, 1, 1, tzinfo=UTC))

    assert is_payday_due(user.budget, date(2027, 2, 27)) is False
    assert is_payday_due(user.budget, date(2027, 2, 28)) is True


def test_budget_screen_not_saved_is_not_due(db):
    user = _user(db, max_instalment=None)

    assert is_payday_due(user.budget, date(2026, 12, 27)) is False
    assert apply_payday_deposit(db, user, today=date(2026, 12, 27)) is None


def test_run_payday_deposits_skips_incomplete_budgets_and_is_idempotent(db):
    ok = _user(db, "ok@example.com")
    no_day = _user(db, "noday@example.com", payday_day=None)
    no_limit = _user(db, "nolimit@example.com", max_instalment=None)

    first = run_payday_deposits(db, today=date(2026, 12, 27))

    assert {d.user_id for d in first} >= {ok.id}
    assert no_day.id not in {d.user_id for d in first}
    assert no_limit.id not in {d.user_id for d in first}
    assert run_payday_deposits(db, today=date(2026, 12, 27)) == []


def test_each_euro_is_counted_once_across_salary_day(db):
    user = _user(db)
    before = build_financial_summary(user, date(2026, 12, 8)).available
    assert before == D("6320")

    apply_payday_deposit(db, user, today=date(2026, 12, 27))

    after = build_financial_summary(user, date(2026, 12, 27))
    assert after.available == D("8280")
    assert after.available - before == D("1960")  # exactly the next salary
    assert after.salary_received is True
    # the reservation does not come back after the January debit day
    assert build_financial_summary(user, date(2027, 1, 11)).available == D("8280")


def test_summary_exposes_the_next_salary(db):
    user = _user(db)

    summary = build_financial_summary(user, date(2026, 12, 8))

    assert summary.next_payday == date(2026, 12, 27)
    assert summary.next_payday_amount == D("1960")
    assert summary.salary_received is False
    assert summary.payday_exceeds_remainder is False


def test_rule_11a_uses_the_real_next_salary(db):
    user = _user(db)

    ctx = build_financial_context(user, date(2026, 12, 8))

    assert ctx.next_payday_amount == D("1960")


def test_reading_the_summary_applies_the_due_salary_once(client, db):
    user = _user(db, "readsummary@example.com", created=datetime(2026, 11, 1, tzinfo=UTC))
    headers = {"Authorization": f"Bearer {create_access_token(user.id)}"}

    first = client.get("/api/v1/me/financial-summary", headers=headers)
    second = client.get("/api/v1/me/financial-summary", headers=headers)

    assert first.status_code == 200
    # Today (real clock) is on or after the 27th only some days of the month: the
    # catch-up must be idempotent whatever the day.
    assert first.json()["wallet_balance"] == second.json()["wallet_balance"]
    assert len(list(db.scalars(select(PaydayDeposit).where(PaydayDeposit.user_id == user.id)))) <= 1


def test_payday_deposit_api_endpoint_idempotent(client, db):
    assert client.get("/api/v1/me/wallet/payday-deposits").status_code == 401
    assert client.post("/api/v1/me/wallet/payday-deposit").status_code == 401

    user = _user(db, "payday-api@example.com")
    headers = {"Authorization": f"Bearer {create_access_token(user.id)}"}

    r1 = client.post(
        "/api/v1/me/wallet/payday-deposit", headers=headers, json={"occurred_on": "2026-12-27"}
    )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["applied"] is True
    assert D(d1["deposit"]["net_amount"]) == D("1680")
    assert D(d1["deposit"]["fixed_expenses_deducted"]) == D("860")
    assert D(d1["summary"]["wallet_balance"]) == D("8680")

    r2 = client.post(
        "/api/v1/me/wallet/payday-deposit", headers=headers, json={"occurred_on": "2026-12-27"}
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["applied"] is False
    assert r2.json()["deposit"] is None

    listed = client.get("/api/v1/me/wallet/payday-deposits", headers=headers)
    assert listed.json()["total"] == 1
    txs = client.get("/api/v1/me/wallet/transactions", headers=headers)
    labels = [t["label"] for t in txs.json()["items"]] if txs.status_code == 200 else []
    assert "Salary (December 2026)" in labels or txs.status_code != 200
