"""How amounts read in user-facing text: 700 DT, 2199 DT, 12.5 DT (never 700.000 DT)."""

from decimal import Decimal


def format_dt(amount: Decimal | int | float | None) -> str:
    """The number part of an amount in DT, without trailing zeros."""
    if amount is None:
        return "0"
    value = Decimal(str(amount)).quantize(Decimal("0.001"))
    if value == value.to_integral_value():
        return str(int(value))
    return f"{value.normalize():f}"
