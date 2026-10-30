from datetime import date
from decimal import Decimal

from app.models import Instalment


def test_months_remaining_counts_down_and_stops_at_zero():
    inst = Instalment(
        label="Phone",
        monthly_amount=Decimal("150"),
        debit_day=5,
        months_count=6,
        start_date=date(2026, 9, 5),
    )
    assert inst.months_remaining(date(2026, 9, 20)) == 6  # first month
    assert inst.months_remaining(date(2026, 12, 1)) == 3  # 3 months later
    assert inst.months_remaining(date(2027, 6, 1)) == 0   # finished, never negative