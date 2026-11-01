"""
Verdict engine — pure-function domain logic for BuyRight.

Usage::

    from app.verdict import compute_verdict, FinancialContext, ProductCandidate

    ctx = FinancialContext(...)
    result = compute_verdict(ctx, ProductCandidate(price=Decimal("199")))
    print(result.verdict, result.reason)
"""

from .engine import STRETCH_TOLERANCE, compute_verdict
from .types import (
    FinancialContext,
    InstalmentOption,
    ProductCandidate,
    Verdict,
    VerdictResult,
    verdict_label,
)

__all__ = [
    "STRETCH_TOLERANCE",
    "FinancialContext",
    "InstalmentOption",
    "ProductCandidate",
    "Verdict",
    "VerdictResult",
    "compute_verdict",
    "verdict_label",
]
