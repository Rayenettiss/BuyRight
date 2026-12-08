"""Unit tests for the financial calculation engine (M4-03).

These are pure-function tests — no database, no network.

Covered rules:
  Rule 1  monthly_remainder = incomes − fixed_expenses − instalments
  Rule 2  available = wallet_balance − savings − instalments_before_next_payday
  Rule 6  negative available → warning
  Rule 7  deprecated (the salary deposit is the remainder)
  Rule 8  variable income → min of history
"""

from datetime import date
from decimal import Decimal

import pytest

from app.services.financial import (
    BudgetData,
    IncomeData,
    InstalmentData,
    available_to_spend,
    debit_dates,
    instalments_before_next_payday,
    is_negative_available,
    monthly_remainder,
    pay_cycle,
    payday_deposit_amount,
    total_fixed_expenses,
    total_income,
    total_instalment_payments,
)

D = Decimal
ZERO = D("0")


# ── Rule 8: variable income uses min of history ──────────────────────

class TestIncomeEffective:
    def test_fixed_income_uses_declared(self):
        i = IncomeData(amount=D("1800"), is_variable=False)
        assert i.effective == D("1800")

    def test_variable_with_history_uses_min(self):
        i = IncomeData(
            amount=D("2000"),
            is_variable=True,
            monthly_history=[D("2200"), D("1600"), D("1900")],
        )
        assert i.effective == D("1600")

    def test_variable_without_history_falls_back(self):
        i = IncomeData(amount=D("2000"), is_variable=True, monthly_history=[])
        assert i.effective == D("2000")


# ── Total helpers ─────────────────────────────────────────────────────

class TestTotals:
    def test_total_income_sums(self):
        incomes = [
            IncomeData(amount=D("1800")),
            IncomeData(amount=D("200")),
        ]
        assert total_income(incomes) == D("2000")

    def test_total_income_empty(self):
        assert total_income([]) == ZERO

    def test_total_fixed_expenses(self):
        assert total_fixed_expenses([D("450"), D("50"), D("30")]) == D("530")

    def test_total_instalment_payments_skips_finished(self):
        insts = [
            InstalmentData(monthly_amount=D("150"), debit_day=5, months_remaining=3),
            InstalmentData(monthly_amount=D("100"), debit_day=10, months_remaining=0),
        ]
        assert total_instalment_payments(insts) == D("150")


# ── Rule 1: monthly remainder ────────────────────────────────────────

class TestMonthlyRemainder:
    def test_positive_remainder(self):
        incomes = [IncomeData(amount=D("1800"))]
        expenses = [D("450"), D("50")]
        insts = [InstalmentData(monthly_amount=D("150"), debit_day=5, months_remaining=6)]
        # 1800 − 500 − 150 = 1150
        assert monthly_remainder(incomes, expenses, insts) == D("1150")

    def test_negative_remainder(self):
        incomes = [IncomeData(amount=D("500"))]
        expenses = [D("400")]
        insts = [InstalmentData(monthly_amount=D("200"), debit_day=5, months_remaining=3)]
        # 500 − 400 − 200 = −100
        assert monthly_remainder(incomes, expenses, insts) == D("-100")

    def test_no_obligations(self):
        incomes = [IncomeData(amount=D("1000"))]
        assert monthly_remainder(incomes, [], []) == D("1000")

    def test_empty_everything(self):
        assert monthly_remainder([], [], []) == ZERO


# ── Rule 2: available to spend ───────────────────────────────────────

class TestAvailableToSpend:
    def test_basic_available(self):
        budget = BudgetData(wallet_balance=D("1000"), savings=D("200"), payday_day=25)
        insts = [
            InstalmentData(monthly_amount=D("150"), debit_day=20, months_remaining=3),
        ]
        # today = day 10, payday = 25 → debit_day 20 is in [10, 25) → due
        # available = 1000 − 200 − 150 = 650
        avail = available_to_spend(budget, insts, date(2026, 11, 10))
        assert avail == D("650")

    def test_no_instalments(self):
        budget = BudgetData(wallet_balance=D("500"), savings=D("100"), payday_day=1)
        avail = available_to_spend(budget, [], date(2026, 11, 15))
        # 500 − 100 − 0 = 400
        assert avail == D("400")

    def test_no_budget(self):
        budget = BudgetData()  # all zeros/none
        avail = available_to_spend(budget, [], date(2026, 11, 15))
        assert avail == ZERO


# ── Instalments before next payday (wrap-around) ─────────────────────

class TestInstalmentsBeforePayday:
    def test_payday_later_this_month(self):
        """today=10, payday=25 → debits on day 15 and 20 are due."""
        insts = [
            InstalmentData(monthly_amount=D("100"), debit_day=15, months_remaining=3),
            InstalmentData(monthly_amount=D("200"), debit_day=20, months_remaining=3),
            InstalmentData(monthly_amount=D("50"), debit_day=28, months_remaining=3),  # not in [10,25)
        ]
        total = instalments_before_next_payday(insts, date(2026, 11, 10), payday_day=25)
        assert total == D("300")

    def test_payday_wrap_around(self):
        """today=20, payday=5 → range is [20..31] ∪ [1..4]."""
        insts = [
            InstalmentData(monthly_amount=D("100"), debit_day=25, months_remaining=2),  # in range
            InstalmentData(monthly_amount=D("150"), debit_day=3, months_remaining=2),   # in range
            InstalmentData(monthly_amount=D("200"), debit_day=10, months_remaining=2),  # NOT in range
        ]
        total = instalments_before_next_payday(insts, date(2026, 11, 20), payday_day=5)
        assert total == D("250")

    def test_no_payday_uses_end_of_month(self):
        """No payday → debits from today to end of month."""
        insts = [
            InstalmentData(monthly_amount=D("100"), debit_day=5, months_remaining=2),   # before today → skip
            InstalmentData(monthly_amount=D("200"), debit_day=20, months_remaining=2),  # on or after today
        ]
        total = instalments_before_next_payday(insts, date(2026, 11, 15), payday_day=None)
        assert total == D("200")

    def test_finished_instalment_excluded(self):
        insts = [
            InstalmentData(monthly_amount=D("300"), debit_day=15, months_remaining=0),
        ]
        total = instalments_before_next_payday(insts, date(2026, 11, 10), payday_day=25)
        assert total == ZERO


# ── Rule 6: negative available warning ───────────────────────────────

class TestNegativeAvailableWarning:
    def test_positive_no_warning(self):
        assert is_negative_available(D("100")) is False

    def test_zero_no_warning(self):
        assert is_negative_available(ZERO) is False

    def test_negative_warns(self):
        assert is_negative_available(D("-1")) is True


# ── Rule 7 is deprecated: the salary deposit is the rule 1 remainder ──

class TestPaydayDepositAmount:
    def test_positive_remainder_is_added(self):
        assert payday_deposit_amount(D("1960")) == D("1960")

    def test_negative_remainder_adds_nothing(self):
        assert payday_deposit_amount(D("-380")) == ZERO


# ── Rule 2: the instalments the wallet still owes this pay cycle ──────

PC = InstalmentData(
    monthly_amount=D("280"),
    debit_day=10,
    months_remaining=9,
    start_date=date(2026, 11, 1),
    months_count=10,
)


@pytest.mark.parametrize(
    ("today", "received", "owed_since", "expected"),
    [
        (date(2026, 12, 8), False, date(2026, 12, 8), "280"),
        (date(2026, 12, 11), False, date(2026, 12, 1), "280"),  # past-day debit still owed
        (date(2026, 12, 11), False, date(2026, 12, 11), "0"),  # budget created after it
        (date(2026, 12, 27), True, date(2026, 12, 1), "0"),  # salary already paid it out
        (date(2026, 12, 27), False, date(2026, 12, 1), "280"),  # next cycle: January debit
        (date(2027, 1, 5), True, date(2026, 12, 1), "0"),
    ],
)
def test_reserve_table(today, received, owed_since, expected):
    got = instalments_before_next_payday(
        [PC], today, 27, salary_received=received, owed_since=owed_since
    )
    assert got == D(expected)


def test_reserve_without_payday_day_is_legacy():
    assert instalments_before_next_payday([PC], date(2026, 12, 8), None) == D("280")
    assert instalments_before_next_payday([PC], date(2026, 12, 11), None) == ZERO


def test_pay_cycle_clamps_short_months():
    assert pay_cycle(31, date(2027, 2, 28)) == (date(2027, 2, 28), date(2027, 3, 31))
    assert pay_cycle(31, date(2027, 2, 27)) == (date(2027, 1, 31), date(2027, 2, 28))
    assert pay_cycle(27, date(2026, 12, 27)) == (date(2026, 12, 27), date(2027, 1, 27))


def test_debit_dates_stop_after_months_count():
    two = InstalmentData(
        D("280"), 10, 1, start_date=date(2026, 11, 1), months_count=2
    )
    assert debit_dates(two, date(2026, 12, 1), date(2027, 1, 1)) == [date(2026, 12, 10)]
    assert debit_dates(two, date(2027, 1, 1), date(2027, 2, 1)) == []


# ── Integration: full scenario ────────────────────────────────────────

class TestFullScenario:
    """Realistic student scenario: salary 800 DT, rent 250, phone instalment 150."""

    def test_student_budget(self):
        incomes = [IncomeData(amount=D("800"))]
        expenses = [D("250")]
        insts = [
            InstalmentData(monthly_amount=D("150"), debit_day=5, months_remaining=6),
        ]
        remainder = monthly_remainder(incomes, expenses, insts)
        assert remainder == D("400")

        budget = BudgetData(
            wallet_balance=D("500"),
            payday_day=25,
            savings=D("50"),
            monthly_purchase_limit=D("300"),
        )
        avail = available_to_spend(budget, insts, date(2026, 11, 10))
        # debit_day 5 is NOT in [10, 25) → no debit due
        # available = 500 − 50 − 0 = 450
        assert avail == D("450")
        assert is_negative_available(avail) is False
