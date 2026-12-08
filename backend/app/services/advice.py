"""Advice for one product: what the user can do, and better options nearby.

Everything here is computed by rules from the user's money and the catalog
(doc 07: "AI (Gemini) only words the explanation from the computed facts").
The verdict itself never changes here; this only explains it and adds options.

Facts
  - fits_now          rule 10: buy it today.
  - wait_for_payday   rule 11 (a): fits after the next payday (date and amount).
  - instalment_plan   doc 05: price / months for 3, 6 and 12 months, compared
                      with the user's largest accepted instalment. Computed, not
                      a shop offer: shops publish no plans in the catalog yet.
  - save_for          rule 12: months of saving, and the payday it becomes
                      affordable (the "affordable from" date).
  - cannot_save       rule 12: nothing is left each month to save.
  - over_limit        rules 4 and 10: the monthly shopping limit left is below
                      the price (raising the limit is the user's choice).

Alternatives (same category, the user's own shops, never unavailable)
  - same_price        within 15 % of the price, with a better verdict (or the
                      same verdict and a better score).
  - cheaper_fit       when the product does not fit today: the closest products
                      that do, at 40 % of the price or more (F14 "closer
                      alternatives"; cheaper than that is rarely the same kind
                      of product).
  - upgrade           up to 30 % more expensive and close to it: "add X DT",
                      with the spec differences (doc 06 §7: comparison from the
                      structured specs, not from embeddings or a model).
"""

from __future__ import annotations

import calendar
import logging
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_UP, Decimal
from enum import StrEnum

from qdrant_client import QdrantClient
from qdrant_client import models as qm
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.money import format_dt
from app.models.catalog import Product
from app.models.user import User
from app.services.embedder import Embedder
from app.services.indexer import VECTOR_NAME
from app.services.products import (
    VERDICT_RANK,
    RatedProduct,
    build_financial_context,
    list_products,
)
from app.verdict.types import FinancialContext, StretchVia, Verdict

logger = logging.getLogger("app.advice")

ZERO = Decimal("0")
PLAN_MONTHS = (3, 6, 12)
SAME_PRICE_BAND = Decimal("0.15")
UPGRADE_BAND = Decimal("0.30")
#: A cheaper alternative costs at least this share of the price: below it, it is
#: rarely the same kind of product (a 94 DT laptop cooler for a 2749 DT laptop,
#: when the shop files both under Laptops).
CHEAPER_FLOOR = Decimal("0.40")
MAX_PER_KIND = 2
#: Candidates loaded from the user's list (same category).
CANDIDATES = 200


class FactCode(StrEnum):
    FITS_NOW = "fits_now"
    WAIT_FOR_PAYDAY = "wait_for_payday"
    INSTALMENT_PLAN = "instalment_plan"
    SAVE_FOR = "save_for"
    CANNOT_SAVE = "cannot_save"
    OVER_LIMIT = "over_limit"
    NO_BUDGET = "no_budget"


class AlternativeKind(StrEnum):
    SAME_PRICE = "same_price"
    CHEAPER_FIT = "cheaper_fit"
    UPGRADE = "upgrade"


@dataclass(frozen=True)
class Fact:
    code: FactCode
    text: str
    amount: Decimal | None = None  # the amount the fact is about (DT)
    on: date | None = None  # the day it applies (payday, affordable from)
    months: int | None = None
    fits: bool | None = None  # instalment plan: under the largest accepted instalment


@dataclass(frozen=True)
class SpecDiff:
    name: str
    this: str | None
    other: str | None


@dataclass(frozen=True)
class Alternative:
    kind: AlternativeKind
    item: RatedProduct
    price_difference: Decimal  # other price - this price (positive: costs more)
    similarity: float | None
    spec_diffs: tuple[SpecDiff, ...] = ()


@dataclass(frozen=True)
class AdviceFacts:
    item: RatedProduct
    has_budget: bool
    facts: tuple[Fact, ...]
    alternatives: tuple[Alternative, ...] = field(default_factory=tuple)


# ── Dates ────────────────────────────────────────────────────────────


def _on_day(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def _add_months(year: int, month: int, months: int) -> tuple[int, int]:
    index = year * 12 + (month - 1) + months
    return index // 12, index % 12 + 1


def next_payday(payday_day: int | None, today: date) -> date | None:
    """The next payday after today (a payday today counts as received)."""
    if not payday_day:
        return None
    this_month = _on_day(today.year, today.month, payday_day)
    if this_month > today:
        return this_month
    year, month = _add_months(today.year, today.month, 1)
    return _on_day(year, month, payday_day)


def payday_after(first: date, payday_day: int, months: int) -> date:
    """The payday *months* after *first* (0: *first* itself)."""
    year, month = _add_months(first.year, first.month, months)
    return _on_day(year, month, payday_day)


# ── Facts ────────────────────────────────────────────────────────────


def instalment_plans(
    price: Decimal, max_instalment: Decimal
) -> list[tuple[int, Decimal, bool]]:
    """(months, monthly amount rounded up to the dinar, under the max) for 3/6/12 months.

    Whole dinars, rounded up: an estimate the user can read at a glance, and
    never below what a shop plan would ask.
    """
    plans = []
    for months in PLAN_MONTHS:
        monthly = (price / months).quantize(Decimal("1"), rounding=ROUND_UP)
        plans.append((months, monthly, max_instalment > 0 and monthly <= max_instalment))
    return plans


def build_facts(
    item: RatedProduct,
    ctx: FinancialContext,
    *,
    payday_day: int | None,
    instalments_enabled: bool,
    today: date,
) -> tuple[Fact, ...]:
    """What the user can do about this product, from rules 10 to 12."""
    if not ctx.has_budget or item.result.verdict is None or item.best_offer is None:
        return (
            Fact(
                FactCode.NO_BUDGET,
                "Complete your budget to see when and how you can buy it.",
            ),
        )
    price = item.best_offer.price
    result = item.result
    payday = next_payday(payday_day, today)
    facts: list[Fact] = []

    if result.verdict is Verdict.IN_BUDGET:
        left = ctx.available_amount - price
        facts.append(
            Fact(
                FactCode.FITS_NOW,
                f"You can buy it today: {format_dt(left)} DT stays available after it.",
                amount=left,
            )
        )
        return tuple(facts)

    if result.stretch_via is StretchVia.PAYDAY:
        after = ctx.available_amount + ctx.next_payday_amount
        when = f"on {payday:%d %B}" if payday else "after your next payday"
        facts.append(
            Fact(
                FactCode.WAIT_FOR_PAYDAY,
                f"Wait for your payday {when}: you will have {format_dt(after)} DT "
                f"available, enough for this {format_dt(price)} DT product.",
                amount=after,
                on=payday,
            )
        )

    if instalments_enabled:
        for months, monthly, fits in instalment_plans(price, ctx.max_instalment):
            if fits:
                text = (
                    f"In {months} instalments it would be {format_dt(monthly)} DT a month, "
                    f"under your largest accepted instalment ({format_dt(ctx.max_instalment)} DT), "
                    "if the shop offers this plan."
                )
            else:
                text = (
                    f"In {months} instalments it would be {format_dt(monthly)} DT a month, "
                    f"above your largest accepted instalment ({format_dt(ctx.max_instalment)} DT)."
                )
            facts.append(
                Fact(FactCode.INSTALMENT_PLAN, text, amount=monthly, months=months, fits=fits)
            )

    if result.over_limit and ctx.monthly_limit_remaining is not None:
        facts.append(
            Fact(
                FactCode.OVER_LIMIT,
                f"Your monthly shopping limit has {format_dt(ctx.monthly_limit_remaining)} DT "
                f"left and this product costs {format_dt(price)} DT: raise the limit in your "
                "budget if you want to buy it.",
                amount=ctx.monthly_limit_remaining,
            )
        )

    if result.verdict is Verdict.OVER_BUDGET:
        months = result.months_to_save
        if months is None and result.over_limit and price <= ctx.available_amount:
            pass  # only the limit blocks it: saving changes nothing
        elif months is None:
            facts.append(
                Fact(
                    FactCode.CANNOT_SAVE,
                    "Nothing is left at the end of the month to save for it with your current budget.",
                )
            )
        elif months > 0:
            ready = (
                payday_after(payday, payday_day, months - 1) if payday and payday_day else None
            )
            when = f", around {ready:%d %B %Y}" if ready else ""
            facts.append(
                Fact(
                    FactCode.SAVE_FOR,
                    f"Saving {format_dt(ctx.monthly_remainder)} DT a month, you can afford it "
                    f"in about {months} month{'s' if months > 1 else ''}{when}.",
                    amount=price - ctx.available_amount,
                    on=ready,
                    months=months,
                )
            )
    return tuple(facts)


# ── Alternatives ─────────────────────────────────────────────────────


def neighbours(
    qdrant: QdrantClient | None, product: Product, limit: int = 50
) -> dict[int, float] | None:
    """Cosine similarity of the closest products of the same category (product vectors)."""
    if qdrant is None:
        return None
    try:
        response = qdrant.query_points(
            settings.qdrant_products_collection,
            query=product.id,
            using=VECTOR_NAME,
            query_filter=qm.Filter(
                must=[
                    qm.FieldCondition(
                        key="category_id", match=qm.MatchValue(value=product.category_id)
                    )
                ],
                must_not=[
                    qm.FieldCondition(
                        key="availability", match=qm.MatchValue(value="unavailable")
                    )
                ],
            ),
            limit=limit,
        )
    except Exception as exc:
        logger.warning("Similar products search failed, using the category only: %s", exc)
        return None
    return {int(point.id): float(point.score) for point in response.points}


def _spec_value(value: object) -> str | None:
    if value is None or value == "":
        return None
    return str(value)


def spec_diffs(this: Product, other: Product) -> tuple[SpecDiff, ...]:
    """Specs that differ between two products (doc 06 §7: structured specs only)."""
    mine = this.specifications or {}
    theirs = other.specifications or {}
    diffs = []
    for name in dict.fromkeys([*mine.keys(), *theirs.keys()]):
        a, b = _spec_value(mine.get(name)), _spec_value(theirs.get(name))
        if b is not None and a != b:
            diffs.append(SpecDiff(name, a, b))
    return tuple(diffs[:6])


def _better(candidate: RatedProduct, item: RatedProduct) -> bool:
    mine = VERDICT_RANK[item.result.verdict]
    theirs = VERDICT_RANK[candidate.result.verdict]
    if theirs != mine:
        return theirs < mine
    return (candidate.score or 0) > (item.score or 0)


def pick_alternatives(
    item: RatedProduct,
    candidates: list[RatedProduct],
    similarity: dict[int, float] | None,
) -> tuple[Alternative, ...]:
    """Same price, cheaper that fits, and one upgrade (see the module docstring)."""
    assert item.best_offer is not None
    price = item.best_offer.price
    product = item.product
    others = [
        c
        for c in candidates
        if c.product.id != product.id
        and c.best_offer is not None
        and c.product.category_id == product.category_id
        and (similarity is None or c.product.id in similarity)
    ]

    def sim(c: RatedProduct) -> float:
        return similarity.get(c.product.id, 0.0) if similarity else 0.0

    def rank(c: RatedProduct):
        return (VERDICT_RANK[c.result.verdict], -sim(c), -(c.score or 0), c.best_offer.price)

    def alternative(kind: AlternativeKind, c: RatedProduct) -> Alternative:
        assert c.best_offer is not None
        return Alternative(
            kind=kind,
            item=c,
            price_difference=c.best_offer.price - price,
            similarity=sim(c) if similarity is not None else None,
            spec_diffs=spec_diffs(product, c.product),
        )

    chosen: list[Alternative] = []
    used: set[int] = set()

    same = sorted(
        (
            c
            for c in others
            if abs(c.best_offer.price - price) <= price * SAME_PRICE_BAND and _better(c, item)
        ),
        key=rank,
    )
    for c in same[:MAX_PER_KIND]:
        chosen.append(alternative(AlternativeKind.SAME_PRICE, c))
        used.add(c.product.id)

    if item.result.verdict is not None and item.result.verdict is not Verdict.IN_BUDGET:
        fitting = sorted(
            (
                c
                for c in others
                if c.product.id not in used
                and c.result.verdict is Verdict.IN_BUDGET
                and price * CHEAPER_FLOOR <= c.best_offer.price < price
            ),
            key=lambda c: (-sim(c), -(c.score or 0), -c.best_offer.price),
        )
        for c in fitting[:MAX_PER_KIND]:
            chosen.append(alternative(AlternativeKind.CHEAPER_FIT, c))
            used.add(c.product.id)

    # An upgrade must bring something visible (a spec that differs); the closest
    # product wins, then the smallest extra cost.
    upgrades = sorted(
        (
            c
            for c in others
            if c.product.id not in used
            and price < c.best_offer.price <= price * (1 + UPGRADE_BAND)
            and c.result.verdict is not None
            and spec_diffs(product, c.product)
        ),
        key=lambda c: (-round(sim(c), 2), c.best_offer.price, -(c.score or 0)),
    )
    if upgrades:
        chosen.append(alternative(AlternativeKind.UPGRADE, upgrades[0]))
    return tuple(chosen)


# ── Entry point ──────────────────────────────────────────────────────


def build_advice(
    db: Session,
    user: User,
    item: RatedProduct,
    *,
    today: date | None = None,
    qdrant: QdrantClient | None = None,
    embedder: Embedder | None = None,
) -> AdviceFacts:
    """Facts and alternatives for one rated product of the user."""
    today = today or date.today()
    ctx = build_financial_context(user, today)
    budget = user.budget
    facts = build_facts(
        item,
        ctx,
        payday_day=budget.payday_day if budget else None,
        instalments_enabled=bool(budget and "instalments" in (budget.payment_methods or [])),
        today=today,
    )
    if item.best_offer is None:
        return AdviceFacts(item, ctx.has_budget, facts)

    candidates, _, _ = list_products(
        db,
        user,
        page=1,
        page_size=CANDIDATES,
        category_id=item.product.category_id,
        today=today,
        qdrant=qdrant,
        embedder=embedder,
    )
    # No neighbours at all (product not indexed yet): fall back to the category.
    similarity = neighbours(qdrant, item.product) or None
    alternatives = pick_alternatives(item, candidates, similarity)
    return AdviceFacts(item, ctx.has_budget, facts, alternatives)
