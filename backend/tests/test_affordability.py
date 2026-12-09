"""Affordable-from date and instalment simulation (M7-05): rules 11 (a), 12, the payday
model and the monthly limit (fixed and %). Pure parts table-driven; the endpoint on the DB."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import insert

from app.core.security import create_access_token
from app.models.catalog import Product, ProductOffer, Shop
from app.models.profile import Budget, Category, Income, user_shops
from app.models.user import User
from app.services import advice
from app.services.affordability import (
    AffordableCode,
    LimitSettings,
    affordable_from,
    simulate_instalments,
)
from app.services.financial import add_months, on_day
from app.verdict.engine import compute_verdict
from app.verdict.types import FinancialContext, ProductCandidate, StretchVia, Verdict

TODAY = date(2026, 12, 9)
D = Decimal


def ctx(available, deposit, remainder=None, limit_remaining=None, max_inst="0", has_budget=True):
    return FinancialContext(
        has_budget=has_budget,
        available_amount=D(available),
        monthly_limit_remaining=D(limit_remaining) if limit_remaining is not None else None,
        next_payday_amount=D(deposit),
        max_instalment=D(max_inst),
        monthly_remainder=D(remainder if remainder is not None else deposit),
    )


def limit(mode=None, fixed=None, percent=None, used="0"):
    return LimitSettings(
        mode, D(fixed) if fixed is not None else None, D(percent) if percent is not None else None, D(used)
    )


NO_LIMIT = limit("off")

# price, ctx, limit, payday_day, today, code, date, months
AFFORDABLE_CASES = [
    pytest.param("400", ctx("500", "800"), NO_LIMIT, 27, TODAY, "now", TODAY, 0, id="fits-now"),
    pytest.param("1000", ctx("500", "800"), NO_LIMIT, 27, TODAY, "payday", date(2026, 12, 27), 1, id="payday"),
    pytest.param("2000", ctx("500", "800"), NO_LIMIT, 27, TODAY, "saving", date(2027, 1, 27), 2, id="two-paydays"),
    pytest.param("2000", ctx("500", "800"), NO_LIMIT, 31, date(2027, 1, 10), "saving", date(2027, 2, 28), 2, id="clamps-31"),
    pytest.param("1000", ctx("500", "800"), NO_LIMIT, 27, date(2026, 12, 27), "payday", date(2027, 1, 27), 1, id="payday-today-is-received"),
    pytest.param("1000", ctx("500", "0", remainder="0"), NO_LIMIT, 27, TODAY, "cannot_save", None, None, id="no-deposit"),
    pytest.param("1000", ctx("500", "0", remainder="-50"), NO_LIMIT, 27, TODAY, "cannot_save", None, None, id="negative-remainder"),
    pytest.param("1000", ctx("500", "800"), NO_LIMIT, None, TODAY, "no_payday", None, None, id="no-payday-day"),
    pytest.param("200", ctx("500", "800", limit_remaining="50"), limit("fixed", 300, used=250), 27, TODAY, "limit_reset", date(2027, 1, 1), 1, id="fixed-limit-resets"),
    pytest.param("200", ctx("500", "800", limit_remaining="150"), limit("fixed", 150), 27, TODAY, "limit_too_low", None, None, id="fixed-limit-too-low"),
    pytest.param("400", ctx("500", "800", limit_remaining="250"), limit("percent", percent=50), 27, TODAY, "payday", date(2026, 12, 27), 1, id="percent-grows-with-money"),
    pytest.param("250", ctx("500", "800", limit_remaining="200"), limit("percent", percent=50, used="100"), 27, TODAY, "payday", date(2026, 12, 27), 1, id="percent-with-used"),
    pytest.param("500", ctx("-200", "800"), NO_LIMIT, 27, TODAY, "payday", date(2026, 12, 27), 1, id="rule-6-negative-available"),
    pytest.param("400", ctx("500", "800", has_budget=False), NO_LIMIT, 27, TODAY, None, None, None, id="no-budget"),
    pytest.param("1000", ctx("500", "800", limit_remaining="500"), limit("percent", percent=100), 27, TODAY, "payday", date(2026, 12, 27), 1, id="percent-100-like-no-limit"),
    pytest.param("400", ctx("500", "800", limit_remaining="500"), limit("percent", percent=100), 27, TODAY, "now", TODAY, 0, id="percent-100-now"),
]


@pytest.mark.parametrize(
    "price,context,lim,payday_day,today,code,on,months", AFFORDABLE_CASES
)
def test_affordable_from(price, context, lim, payday_day, today, code, on, months):
    result = affordable_from(D(price), context, lim, payday_day, today)
    if code is None:
        assert result is None
        return
    assert result.code == AffordableCode(code)
    assert result.on == on
    assert result.months == months
    assert result.text


def test_texts_read_like_the_spec():
    c = ctx("500", "800")
    assert affordable_from(D(400), c, NO_LIMIT, 27, TODAY).text == "You can buy it today."
    assert (
        affordable_from(D(1000), c, NO_LIMIT, 27, TODAY).text
        == "Affordable from your payday on 27 December 2026."
    )
    assert (
        affordable_from(D(2000), c, NO_LIMIT, 27, TODAY).text
        == "Affordable from 27 January 2027, after 2 paydays of saving."
    )
    too_low = affordable_from(D(200), ctx("500", "800"), limit("fixed", 150), 27, TODAY)
    assert "150 DT" in too_low.text


@pytest.mark.parametrize("price", ["1500", "2000", "3500", "9000"])
def test_same_dates_as_months_to_save_and_the_advice(price):
    c = ctx("500", "800", max_inst="0")
    verdict = compute_verdict(c, ProductCandidate(price=D(price)))
    assert verdict.verdict is Verdict.OVER_BUDGET
    m = verdict.months_to_save
    assert m and m > 0
    result = affordable_from(D(price), c, NO_LIMIT, 27, TODAY)
    assert result.months == m
    first = advice.next_payday(27, TODAY)
    assert result.on == advice.payday_after(first, 27, m - 1)


def test_stretch_by_payday_is_the_next_payday():
    c = ctx("500", "800")
    verdict = compute_verdict(c, ProductCandidate(price=D(1000)))
    assert verdict.stretch_via is StretchVia.PAYDAY
    result = affordable_from(D(1000), c, NO_LIMIT, 27, TODAY)
    assert result.code is AffordableCode.PAYDAY
    assert result.on == advice.next_payday(27, TODAY)


# ---------- Instalment simulation ----------

SIM_CTX = ctx("500", "800", remainder="800", max_inst="400")


def _sim(price="1000", context=SIM_CTX, lim=NO_LIMIT, max_inst="400", verdict=Verdict.STRETCH, enabled=True, today=TODAY):
    return simulate_instalments(
        D(price),
        context,
        lim,
        D(max_inst) if max_inst is not None else None,
        verdict,
        enabled,
        today,
    )


def _blocked(sims):
    return [s.blocked_by for s in sims]


def test_plans_amounts_totals_and_last_payments():
    sims = _sim()
    assert [s.months for s in sims] == [3, 6, 12]
    assert [s.monthly_amount for s in sims] == [334, 167, 84]
    assert [s.total for s in sims] == [1002, 1002, 1008]
    assert [s.last_payment_on for s in sims] == [date(2027, 2, 9), date(2027, 5, 9), date(2027, 11, 9)]
    assert all(s.fits and s.first_payment_on == TODAY for s in sims)
    assert sims[0].text == "3 × 334 DT a month, 1002 DT in total, last payment 9 February 2027."


@pytest.mark.parametrize(
    "kwargs,blocked",
    [
        pytest.param({"max_inst": "150"}, ["max_instalment", "max_instalment", None], id="max-instalment"),
        pytest.param({"max_inst": None}, ["max_instalment_not_set"] * 3, id="max-not-set"),
        pytest.param(
            {
                "context": ctx("500", "800", remainder="800", limit_remaining="100", max_inst="400"),
                "lim": limit("fixed", 300, used="200"),
            },
            ["monthly_limit", "monthly_limit", None],
            id="monthly-limit-first-month",
        ),
        pytest.param(
            {"context": ctx("500", "800", remainder="100", max_inst="400")},
            ["remainder", "remainder", None],
            id="remainder",
        ),
        pytest.param(
            {"context": ctx("50", "800", remainder="800", max_inst="400")},
            ["available"] * 3,
            id="available",
        ),
        pytest.param(
            {
                "context": ctx("500", "800", remainder="800", limit_remaining="500", max_inst="400"),
                "lim": limit("fixed", 300),
            },
            ["monthly_limit", None, None],
            id="later-months-use-the-limit-not-the-total",
        ),
    ],
)
def test_checks_in_order(kwargs, blocked):
    assert _blocked(_sim(**kwargs)) == blocked


def test_fits_means_every_check_holds():
    for sim in _sim(max_inst="150"):
        assert sim.fits == (
            sim.within_max_instalment
            and sim.within_available
            and sim.within_monthly_limit
            and sim.within_remainder
        )
    assert "largest accepted instalment (150 DT)" in _sim(max_inst="150")[0].text


@pytest.mark.parametrize(
    "kwargs",
    [
        pytest.param({"verdict": Verdict.IN_BUDGET}, id="in-budget"),
        pytest.param({"verdict": None}, id="no-verdict"),
        pytest.param({"enabled": False}, id="instalments-off"),
        pytest.param({"context": ctx("500", "800", has_budget=False)}, id="no-budget"),
    ],
)
def test_no_simulation_when_there_is_nothing_to_plan(kwargs):
    assert _sim(**kwargs) == []


def test_last_payment_clamps_short_months():
    sims = _sim(today=date(2027, 1, 31))
    assert sims[0].last_payment_on == date(2027, 3, 31)
    assert on_day(*add_months(2027, 1, 1), 31) == date(2027, 2, 28)
    assert _sim(today=date(2027, 1, 31), price="1000")[1].last_payment_on == date(2027, 6, 30)


# ---------- GET /products/{id} ----------


@pytest.fixture
def catalog(db, whole_catalog_scope):
    laptops = Category(name="Afford Laptops")
    shop = Shop(name="Afford Shop", slug="afford-shop", base_url="https://afford.test", domain="afford.test")
    db.add_all([laptops, shop])
    db.flush()

    def product(key, price):
        item = Product(catalog_key=f"afford-{key}", name=f"Afford {key}", category_id=laptops.id)
        db.add(item)
        db.flush()
        db.add(
            ProductOffer(
                product_id=item.id,
                shop_id=shop.id,
                external_id=f"afford-{key}",
                price=D(price),
                product_url=f"https://afford.test/{key}",
                availability="in_stock",
            )
        )
        db.flush()
        return item

    return {
        "shop": shop,
        "fits": product("fits", "500"),
        "stretch": product("stretch", "1500"),
        "far": product("far", "9000"),
    }


def _user(db, catalog, email, *, budget=True, methods=("card", "instalments"), wallet="1000", income="1500"):
    user = User(email=email, password_hash="x")
    db.add(user)
    db.flush()
    db.execute(insert(user_shops).values(user_id=user.id, shop_id=catalog["shop"].id))
    if budget:
        db.add(Income(user_id=user.id, label="Salary", amount=D(income)))
        db.add(
            Budget(
                user_id=user.id,
                starting_balance=D(wallet),
                payday_day=27,
                savings=D("0"),
                monthly_purchase_limit=None,
                max_instalment=D("300"),
                payment_methods=list(methods),
            )
        )
    db.flush()
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def test_detail_carries_the_date_and_the_simulation(client, db, catalog):
    headers = _user(db, catalog, "afford1@example.com")

    fits = client.get(f"/api/v1/products/{catalog['fits'].id}", headers=headers).json()
    assert fits["verdict"] == "in_budget"
    assert fits["affordable_from"]["code"] == "now"
    assert fits["affordable_from"]["date"] == date.today().isoformat()
    assert fits["instalment_simulation"] == []

    for key in ("stretch", "far"):
        body = client.get(f"/api/v1/products/{catalog[key].id}", headers=headers).json()
        assert body["verdict"] != "in_budget"
        afford = body["affordable_from"]
        assert afford["code"] in {"payday", "saving", "limit_reset", "limit_too_low", "cannot_save", "no_payday"}
        if afford["date"] is not None:
            assert afford["date"] >= date.today().isoformat()
        assert len(body["instalment_simulation"]) == 3
        assert [s["months"] for s in body["instalment_simulation"]] == [3, 6, 12]


def test_detail_has_no_simulation_without_instalments(client, db, catalog):
    headers = _user(db, catalog, "afford2@example.com", methods=("card",))
    body = client.get(f"/api/v1/products/{catalog['stretch'].id}", headers=headers).json()
    assert body["affordable_from"] is not None
    assert body["instalment_simulation"] == []


def test_detail_without_a_budget_has_neither(client, db, catalog):
    headers = _user(db, catalog, "afford3@example.com", budget=False)
    body = client.get(f"/api/v1/products/{catalog['stretch'].id}", headers=headers).json()
    assert body["has_budget"] is False
    assert body["affordable_from"] is None
    assert body["instalment_simulation"] == []


def test_another_users_budget_never_changes_the_answer(client, db, catalog):
    mine = _user(db, catalog, "afford4@example.com")
    before = client.get(f"/api/v1/products/{catalog['far'].id}", headers=mine).json()
    _user(db, catalog, "afford5@example.com", wallet="100000", income="50000")
    after = client.get(f"/api/v1/products/{catalog['far'].id}", headers=mine).json()
    assert after["affordable_from"] == before["affordable_from"]
    assert after["instalment_simulation"] == before["instalment_simulation"]
