"""stretch_via: which sub-condition of rule 11 made a product a STRETCH.

Priority is payday > instalment > overshoot, like the one-sentence reason.
"""

from decimal import Decimal

import pytest

from app.verdict.engine import compute_verdict
from app.verdict.types import (
    FinancialContext,
    InstalmentOption,
    ProductCandidate,
    StretchVia,
    Verdict,
)

PLAN = InstalmentOption(monthly_amount=Decimal("100"), num_months=12, total=Decimal("1200"))


def _ctx(*, has_budget: bool = True, available: str = "500", payday: str = "0") -> FinancialContext:
    return FinancialContext(
        has_budget=has_budget,
        available_amount=Decimal(available),
        monthly_limit_remaining=None,
        next_payday_amount=Decimal(payday),
        max_instalment=Decimal("200"),
        monthly_remainder=Decimal("400"),
    )


@pytest.mark.parametrize(
    ("ctx", "price", "plans", "verdict", "via"),
    [
        # payday alone
        (_ctx(payday="800"), "900", (), Verdict.STRETCH, StretchVia.PAYDAY),
        # payday wins over an instalment plan and over a small overshoot
        (_ctx(payday="800"), "900", (PLAN,), Verdict.STRETCH, StretchVia.PAYDAY),
        (_ctx(payday="100"), "550", (), Verdict.STRETCH, StretchVia.PAYDAY),
        # instalment wins over a small overshoot
        (_ctx(), "550", (PLAN,), Verdict.STRETCH, StretchVia.INSTALMENT),
        (_ctx(), "2000", (PLAN,), Verdict.STRETCH, StretchVia.INSTALMENT),
        # overshoot alone
        (_ctx(), "590", (), Verdict.STRETCH, StretchVia.OVERSHOOT),
        # not a stretch: no via
        (_ctx(), "400", (), Verdict.IN_BUDGET, None),
        (_ctx(), "5000", (), Verdict.OVER_BUDGET, None),
        (_ctx(available="-10"), "50", (PLAN,), Verdict.OVER_BUDGET, None),
        (_ctx(has_budget=False), "400", (), None, None),
    ],
)
def test_stretch_via(ctx, price, plans, verdict, via):
    result = compute_verdict(ctx, ProductCandidate(price=Decimal(price), instalment_options=plans))

    assert result.verdict == verdict
    assert result.stretch_via == via
