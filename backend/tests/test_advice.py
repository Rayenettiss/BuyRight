"""AI advice layer: facts by rules, alternatives, Gemini wording with the template fallback.

No network: Gemini is driven by httpx.MockTransport. Pure parts use small
stand-in objects; the endpoint uses the real database.
"""

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import insert

from app.core.security import create_access_token
from app.main import app
from app.models.catalog import Product, ProductOffer, Shop
from app.models.profile import Budget, Category, Income, user_shops
from app.models.user import User
from app.services import advice as advice_service
from app.services.advice import (
    AdviceFacts,
    AlternativeKind,
    FactCode,
    build_facts,
    instalment_plans,
    next_payday,
    payday_after,
    pick_alternatives,
    spec_diffs,
)
from app.services.explainer import (
    ExplanationSource,
    GeminiExplainer,
    explain,
    get_explainer,
    only_known_numbers,
    template_explanation,
)
from app.services.products import RatedProduct
from app.verdict.engine import compute_verdict
from app.verdict.types import FinancialContext, ProductCandidate

TODAY = date(2026, 12, 8)


def _ctx(
    available="1000", payday="800", max_instalment="300", remainder="500", budget=True, limit=None
):
    return FinancialContext(
        has_budget=budget,
        available_amount=Decimal(available),
        monthly_limit_remaining=Decimal(limit) if limit is not None else None,
        next_payday_amount=Decimal(payday),
        max_instalment=Decimal(max_instalment),
        monthly_remainder=Decimal(remainder),
    )


def _rated(price, ctx, *, pid=1, category=1, score=50, specs=None, name=None):
    product = SimpleNamespace(
        id=pid,
        name=name or f"Product {pid}",
        brand="Acme",
        category_id=category,
        category=SimpleNamespace(name="Laptops"),
        specifications=specs,
        description="",
        offers=[],
    )
    offer = SimpleNamespace(price=Decimal(price), shop=SimpleNamespace(name="Shop"))
    return RatedProduct(
        product=product,
        best_offer=offer,
        result=compute_verdict(ctx, ProductCandidate(price=Decimal(price))),
        score=score,
    )


# ---------- Dates ----------


@pytest.mark.parametrize(
    ("payday_day", "today", "expected"),
    [
        (27, date(2026, 12, 8), date(2026, 12, 27)),
        (27, date(2026, 12, 27), date(2027, 1, 27)),  # today's pay is already in
        (5, date(2026, 12, 8), date(2027, 1, 5)),
        (31, date(2027, 2, 1), date(2027, 2, 28)),  # short month
        (None, date(2026, 12, 8), None),
    ],
)
def test_next_payday(payday_day, today, expected):
    assert next_payday(payday_day, today) == expected


def test_payday_after_counts_whole_months():
    assert payday_after(date(2026, 12, 27), 27, 0) == date(2026, 12, 27)
    assert payday_after(date(2026, 12, 27), 27, 3) == date(2027, 3, 27)
    assert payday_after(date(2027, 1, 31), 31, 1) == date(2027, 2, 28)


# ---------- Facts (rules 10 to 12, computed plans) ----------


def test_instalment_plans_round_up_and_compare_with_the_max():
    plans = instalment_plans(Decimal("1000"), Decimal("200"))

    assert plans == [
        (3, Decimal("334"), False),
        (6, Decimal("167"), True),
        (12, Decimal("84"), True),
    ]
    assert all(not fits for _, _, fits in instalment_plans(Decimal("100"), Decimal("0")))


@pytest.mark.parametrize(
    ("price", "ctx", "instalments", "codes"),
    [
        ("400", _ctx(), True, [FactCode.FITS_NOW]),
        ("1500", _ctx(), False, [FactCode.WAIT_FOR_PAYDAY]),
        ("1500", _ctx(), True, [FactCode.WAIT_FOR_PAYDAY, *[FactCode.INSTALMENT_PLAN] * 3]),
        ("5000", _ctx(), False, [FactCode.SAVE_FOR]),
        ("5000", _ctx(remainder="0"), False, [FactCode.CANNOT_SAVE]),
        ("400", _ctx(budget=False), True, [FactCode.NO_BUDGET]),
        # Only the monthly limit blocks it: no saving fact, the limit fact instead.
        ("1000", _ctx(limit="750", payday="0"), False, [FactCode.OVER_LIMIT]),
        ("900", _ctx(limit="750", payday="0"), False, [FactCode.OVER_LIMIT]),  # stretch
        ("5000", _ctx(limit="750"), False, [FactCode.OVER_LIMIT, FactCode.SAVE_FOR]),
    ],
)
def test_facts_by_verdict(price, ctx, instalments, codes):
    facts = build_facts(
        _rated(price, ctx), ctx, payday_day=27, instalments_enabled=instalments, today=TODAY
    )

    assert [f.code for f in facts] == codes


def test_fits_now_says_what_stays_available():
    ctx = _ctx()
    (fact,) = build_facts(_rated("400", ctx), ctx, payday_day=27, instalments_enabled=False, today=TODAY)

    assert fact.amount == Decimal("600")
    assert "600 DT" in fact.text


def test_wait_for_payday_gives_the_date_and_the_amount():
    ctx = _ctx()
    (fact,) = build_facts(_rated("1500", ctx), ctx, payday_day=27, instalments_enabled=False, today=TODAY)

    assert fact.on == date(2026, 12, 27)
    assert fact.amount == Decimal("1800")
    assert "27 December" in fact.text and "1800 DT" in fact.text


def test_save_for_gives_the_affordable_from_date():
    ctx = _ctx()  # 5000 - 1000 = 4000 to save, 500 a month: 8 months
    (fact,) = build_facts(_rated("5000", ctx), ctx, payday_day=27, instalments_enabled=False, today=TODAY)

    assert fact.months == 8
    assert fact.on == date(2027, 7, 27)  # 8th payday from 27 Dec 2026
    assert fact.amount == Decimal("4000")


def test_over_limit_says_how_much_is_left_and_what_to_do():
    ctx = _ctx(available="3120", limit="750", payday="0")
    (fact,) = build_facts(_rated("2749", ctx), ctx, payday_day=27, instalments_enabled=False, today=TODAY)

    assert fact.code is FactCode.OVER_LIMIT
    assert fact.amount == Decimal("750")
    assert "750 DT left" in fact.text and "raise the limit" in fact.text


def test_computed_plans_say_if_the_shop_offers_it():
    ctx = _ctx()
    facts = build_facts(_rated("1500", ctx), ctx, payday_day=27, instalments_enabled=True, today=TODAY)
    plans = [f for f in facts if f.code is FactCode.INSTALMENT_PLAN]

    assert [(f.months, f.fits) for f in plans] == [(3, False), (6, True), (12, True)]
    assert all("if the shop offers this plan" in f.text for f in plans if f.fits)


# ---------- Alternatives ----------


def test_same_price_alternative_needs_a_better_verdict_or_score():
    ctx = _ctx(available="1000", payday="0")
    item = _rated("1100", ctx, pid=1, score=60)  # stretch (small overshoot)
    cheaper_fitting = _rated("990", ctx, pid=2, score=40)  # in budget, within 15 %
    same_but_worse = _rated("1120", ctx, pid=3, score=10)
    other_category = _rated("1000", ctx, pid=4, category=2, score=99)

    chosen = pick_alternatives(item, [item, cheaper_fitting, same_but_worse, other_category], None)

    assert [(a.kind, a.item.product.id) for a in chosen if a.kind is AlternativeKind.SAME_PRICE] == [
        (AlternativeKind.SAME_PRICE, 2)
    ]
    assert all(a.item.product.id != 4 for a in chosen)


def test_cheaper_fit_only_when_the_product_does_not_fit():
    ctx = _ctx(available="1000", payday="0", remainder="100")
    over = _rated("2000", ctx, pid=1)
    fitting = _rated("900", ctx, pid=2)

    kinds = [a.kind for a in pick_alternatives(over, [over, fitting], None)]
    assert AlternativeKind.CHEAPER_FIT in kinds

    fits = _rated("500", ctx, pid=3)
    kinds = [a.kind for a in pick_alternatives(fits, [fits, fitting], None)]
    assert AlternativeKind.CHEAPER_FIT not in kinds


def test_much_cheaper_products_are_not_offered_as_alternatives():
    ctx = _ctx(available="1000", payday="0", remainder="100")
    laptop = _rated("2749", ctx, pid=1)
    cooler = _rated("94", ctx, pid=2)  # filed under the same category by the shop
    small_laptop = _rated("1000", ctx, pid=3)  # 36 % of the price: too far
    fitting_laptop = _rated("1000", _ctx(available="1200", payday="0"), pid=4)

    chosen = pick_alternatives(laptop, [laptop, cooler, small_laptop], None)
    assert all(a.item.product.id != 2 for a in chosen)

    ctx_rich = _ctx(available="1200", payday="0", remainder="100")
    laptop = _rated("2400", ctx_rich, pid=1)
    near = _rated("1100", ctx_rich, pid=5)  # 46 %: kept
    chosen = pick_alternatives(laptop, [laptop, near, fitting_laptop], None)
    assert [a.kind for a in chosen if a.item.product.id == 5] == [AlternativeKind.CHEAPER_FIT]


def test_upgrade_is_up_to_30_percent_more_with_its_spec_differences():
    ctx = _ctx(available="2000")
    item = _rated("1000", ctx, pid=1, specs={"ram_gb": 8, "storage": "256 GB SSD"})
    upgrade = _rated("1250", ctx, pid=2, specs={"ram_gb": 16, "storage": "512 GB SSD", "gpu": "RTX 4050"})
    too_far = _rated("1400", ctx, pid=3, specs={"ram_gb": 32})

    chosen = [a for a in pick_alternatives(item, [item, upgrade, too_far], None) if a.kind is AlternativeKind.UPGRADE]

    assert len(chosen) == 1
    assert chosen[0].item.product.id == 2
    assert chosen[0].price_difference == Decimal("250")
    assert [(d.name, d.this, d.other) for d in chosen[0].spec_diffs] == [
        ("ram_gb", "8", "16"),
        ("storage", "256 GB SSD", "512 GB SSD"),
        ("gpu", None, "RTX 4050"),
    ]


def test_the_cheapest_upgrade_that_adds_something_wins():
    ctx = _ctx(available="2000")
    item = _rated("1500", ctx, pid=1, specs={"ram_gb": 8})
    small_step = _rated("1590", ctx, pid=2, specs={"ram_gb": 16})
    big_step = _rated("1890", ctx, pid=3, specs={"ram_gb": 16, "gpu": "RTX 3050"})
    nothing_new = _rated("1550", ctx, pid=4, specs={"ram_gb": 8})

    chosen = pick_alternatives(item, [item, small_step, big_step, nothing_new], None)

    upgrade = next(a for a in chosen if a.kind is AlternativeKind.UPGRADE)
    assert upgrade.item.product.id == 2
    assert upgrade.price_difference == Decimal("90")


def test_similarity_orders_and_limits_the_candidates():
    ctx = _ctx(available="2000")
    item = _rated("1000", ctx, pid=1, specs={"ram_gb": 8})
    near = _rated("1100", ctx, pid=2, score=10, specs={"ram_gb": 16})
    far = _rated("1050", ctx, pid=3, score=90, specs={"ram_gb": 16})
    unknown = _rated("1100", ctx, pid=4, score=99, specs={"ram_gb": 16})  # not a neighbour

    chosen = pick_alternatives(item, [item, near, far, unknown], {2: 0.9, 3: 0.4})

    upgrade = next(a for a in chosen if a.kind is AlternativeKind.UPGRADE)
    assert upgrade.item.product.id == 2
    assert upgrade.similarity == pytest.approx(0.9)
    assert all(a.item.product.id != 4 for a in chosen)


def test_spec_diffs_ignore_equal_and_missing_on_the_other_side():
    this = SimpleNamespace(specifications={"ram_gb": 8, "os": "Windows"})
    other = SimpleNamespace(specifications={"ram_gb": 8})

    assert spec_diffs(this, other) == ()


# ---------- Wording ----------


def _advice(price="1500", instalments=True, alternatives=()):
    ctx = _ctx()
    item = _rated(price, ctx, name="Acme Laptop 15")
    facts = build_facts(item, ctx, payday_day=27, instalments_enabled=instalments, today=TODAY)
    return AdviceFacts(item, ctx.has_budget, facts, tuple(alternatives))


def _gemini(text: str | None = None, status: int = 200, calls: list | None = None) -> GeminiExplainer:
    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        if status != 200:
            return httpx.Response(status, json={"error": {"code": status}})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}]})

    return GeminiExplainer("test-key", "gemini-test", 2.0, transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("price", ["400", "1500", "5000"])
def test_template_covers_every_verdict(price):
    advice = _advice(price)
    text = template_explanation(advice)

    assert advice.item.result.reason in text
    assert len(text) > len(advice.item.result.reason)


def test_template_without_budget_is_the_rule_20_sentence():
    ctx = _ctx(budget=False)
    item = _rated("400", ctx)
    advice = AdviceFacts(item, False, build_facts(item, ctx, payday_day=27, instalments_enabled=True, today=TODAY))

    assert template_explanation(advice) == "Complete your budget to get a verdict."


def test_gemini_text_is_used_when_it_only_uses_known_numbers():
    calls: list[httpx.Request] = []
    text = "Wait for your payday on 27 December: you will have 1800 DT for this 1500 DT laptop."

    result = explain(_advice(), _gemini(text, calls=calls))

    assert result.source is ExplanationSource.AI
    assert result.text == text
    assert calls[0].headers["x-goog-api-key"] == "test-key"
    assert "gemini-test:generateContent" in str(calls[0].url)


def test_a_number_not_in_the_facts_falls_back_to_the_template():
    calls: list[httpx.Request] = []
    result = explain(_advice(), _gemini("It is 999 DT cheaper at another shop.", calls=calls))

    assert len(calls) == 1
    assert result.source is ExplanationSource.TEMPLATE


@pytest.mark.parametrize("status", [429, 500, 403])
def test_gemini_errors_fall_back_to_the_template(status):
    calls: list[httpx.Request] = []
    result = explain(_advice(), _gemini(status=status, calls=calls))

    assert len(calls) == 1
    assert result.source is ExplanationSource.TEMPLATE


def test_no_key_or_no_budget_never_calls_gemini():
    calls: list[httpx.Request] = []
    ctx = _ctx(budget=False)
    item = _rated("400", ctx)
    no_budget = AdviceFacts(item, False, build_facts(item, ctx, payday_day=27, instalments_enabled=False, today=TODAY))

    assert explain(_advice(), None).source is ExplanationSource.TEMPLATE
    assert explain(no_budget, _gemini("x", calls=calls)).source is ExplanationSource.TEMPLATE
    assert calls == []


def test_the_same_facts_are_worded_once():
    calls: list[httpx.Request] = []
    gemini = _gemini("You can pay it after your payday on 27 December.", calls=calls)

    explain(_advice(), gemini)
    explain(_advice(), gemini)

    assert len(calls) == 1


def test_only_known_numbers():
    payload = {"price": "1500", "date": "2026-12-27", "name": "Galaxy A55"}

    assert only_known_numbers("A55 for 1500 DT on 27/12/2026", payload)
    assert not only_known_numbers("1,500 DT", payload)  # thousands separator: not as given
    assert not only_known_numbers("about 12 months", {"months": 6})


def test_no_key_means_no_explainer(monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "gemini_api_key", "")
    assert get_explainer() is None


# ---------- GET /products/{id}/advice ----------


@pytest.fixture
def catalog(db, whole_catalog_scope):
    laptops = Category(name="Advice Laptops")
    shop = Shop(name="Advice Shop", slug="advice-shop", base_url="https://advice.test", domain="advice.test")
    db.add_all([laptops, shop])
    db.flush()

    def product(key, price, specs):
        item = Product(
            catalog_key=f"advice-{key}",
            name=f"Advice {key}",
            category_id=laptops.id,
            image_url=f"https://img.test/{key}.jpg",
            specifications=specs,
        )
        db.add(item)
        db.flush()
        db.add(
            ProductOffer(
                product_id=item.id,
                shop_id=shop.id,
                external_id=f"advice-{key}",
                price=Decimal(price),
                product_url=f"https://advice.test/{key}",
                availability="in_stock",
            )
        )
        db.flush()
        return item

    return {
        "laptops": laptops,
        "shop": shop,
        "base": product("base", "1500", {"ram_gb": 8}),
        "bigger": product("bigger", "1800", {"ram_gb": 16}),
        "small": product("small", "900", {"ram_gb": 8}),
    }


def _user(db, catalog):
    user = User(email="advice@example.com", password_hash="x")
    db.add(user)
    db.flush()
    db.execute(insert(user_shops).values(user_id=user.id, shop_id=catalog["shop"].id))
    db.add(Income(user_id=user.id, label="Salary", amount=Decimal("1500")))
    db.add(
        Budget(
            user_id=user.id,
            starting_balance=Decimal("1000"),
            payday_amount=Decimal("800"),
            payday_day=27,
            savings=Decimal("0"),
            monthly_purchase_limit=None,
            max_instalment=Decimal("300"),
            payment_methods=["card", "instalments"],
        )
    )
    db.flush()
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def test_advice_endpoint_returns_facts_alternatives_and_the_template(client, db, catalog):
    headers = _user(db, catalog)
    app.dependency_overrides[get_explainer] = lambda: None

    try:
        response = client.get(f"/api/v1/products/{catalog['base'].id}/advice", headers=headers)
    finally:
        app.dependency_overrides.pop(get_explainer, None)

    assert response.status_code == 200
    body = response.json()
    assert body["has_budget"] is True
    assert body["explanation_source"] == "template"
    codes = [f["code"] for f in body["facts"]]
    assert codes[0] == "wait_for_payday"
    assert "instalment_plan" in codes
    kinds = {a["kind"]: a for a in body["alternatives"]}
    assert kinds["cheaper_fit"]["product"]["name"] == "Advice small"
    assert kinds["upgrade"]["product"]["name"] == "Advice bigger"
    assert Decimal(kinds["upgrade"]["price_difference"]) == Decimal("300")
    assert kinds["upgrade"]["spec_differences"] == [{"name": "ram_gb", "this": "8", "other": "16"}]


def test_advice_endpoint_needs_login_and_a_real_product(client, db, catalog):
    headers = _user(db, catalog)

    assert client.get(f"/api/v1/products/{catalog['base'].id}/advice").status_code == 401
    missing = client.get("/api/v1/products/999999/advice", headers=headers)
    assert missing.status_code == 404


def test_build_advice_without_qdrant_uses_the_category(db, catalog):
    _user(db, catalog)
    user = db.query(User).filter_by(email="advice@example.com").one()
    from app.services.products import get_product

    item, _ = get_product(db, user, catalog["base"].id)
    result = advice_service.build_advice(db, user, item, today=TODAY)

    assert {a.item.product.name for a in result.alternatives} == {"Advice small", "Advice bigger"}
