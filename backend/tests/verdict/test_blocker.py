"""blocker: what keeps a product from "Fits your budget" (rules 2, 4, 6, 10).

The verdict is not changed by it; it only says which rule is in the way.
"""

from decimal import Decimal

import pytest

from app.verdict.engine import blocker_text, compute_verdict
from app.verdict.types import Blocker, FinancialContext, ProductCandidate, Verdict


def _ctx(
    *,
    has_budget: bool = True,
    available: str = "500",
    left: str | None = None,
    payday: str = "0",
) -> FinancialContext:
    return FinancialContext(
        has_budget=has_budget,
        available_amount=Decimal(available),
        monthly_limit_remaining=Decimal(left) if left is not None else None,
        next_payday_amount=Decimal(payday),
        max_instalment=Decimal("0"),
        monthly_remainder=Decimal("400"),
    )


@pytest.mark.parametrize(
    ("ctx", "price", "verdict", "blocker", "amount", "text"),
    [
        # only the monthly limit is short (rule 4)
        (_ctx(available="3000", left="540"), "900", Verdict.OVER_BUDGET,
         Blocker.MONTHLY_LIMIT, "540", "Above your monthly limit (540 DT left)"),
        # a small overshoot of the limit is a stretch, the blocker is the same
        (_ctx(available="3000", left="540"), "600", Verdict.STRETCH,
         Blocker.MONTHLY_LIMIT, "540", "Above your monthly limit (540 DT left)"),
        # nothing left of the limit
        (_ctx(available="3000", left="0"), "100", Verdict.OVER_BUDGET,
         Blocker.LIMIT_REACHED, None, "Monthly limit reached for this month"),
        # only the money available is short (rule 2)
        (_ctx(available="500"), "700", Verdict.OVER_BUDGET,
         Blocker.AVAILABLE, "200", "needs 200 DT more"),
        # a stretch through the next pay-day still has price > available
        (_ctx(available="500", payday="500"), "900", Verdict.STRETCH,
         Blocker.AVAILABLE, "400", "needs 400 DT more"),
        # both are short
        (_ctx(available="500", left="300"), "2000", Verdict.OVER_BUDGET,
         Blocker.AVAILABLE_AND_LIMIT, "1500", "Needs 1500 DT more, and above your monthly limit"),
        # rule 6
        (_ctx(available="-10"), "50", Verdict.OVER_BUDGET,
         Blocker.NEGATIVE_AVAILABLE, None, "Your savings and instalments use all your money"),
        # it fits: no blocker (rule 10)
        (_ctx(available="500", left="600"), "400", Verdict.IN_BUDGET, None, None, None),
        # no budget: no verdict, no blocker (rule 20)
        (_ctx(has_budget=False), "400", None, None, None, None),
    ],
)
def test_blocker(ctx, price, verdict, blocker, amount, text):
    result = compute_verdict(ctx, ProductCandidate(price=Decimal(price)))

    assert result.verdict == verdict
    assert result.blocker == blocker
    assert result.blocker_amount == (Decimal(amount) if amount is not None else None)
    if blocker is not None:
        assert text in blocker_text(result.blocker, result.blocker_amount)


@pytest.mark.parametrize("blocker", list(Blocker))
def test_every_blocker_has_a_text_without_none(blocker):
    text = blocker_text(blocker, Decimal("12.5"))

    assert text
    assert "None" not in text
