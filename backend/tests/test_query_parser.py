"""Price parser for search queries (M6-04): table-driven, no database."""

from decimal import Decimal

import pytest

from app.services.query_parser import parse_query

D = Decimal

# (query, text, price_min, price_max)
CASES = [
    # max words
    ("phone under 200 DT", "phone", None, D(200)),
    ("phone below 200", "phone", None, D(200)),
    ("phone less than 200 dt", "phone", None, D(200)),
    ("phone max 200", "phone", None, D(200)),
    ("phone maximum 200 TND", "phone", None, D(200)),
    ("phone up to 200 DT", "phone", None, D(200)),
    ("phone at most 200", "phone", None, D(200)),
    ("phone < 200", "phone", None, D(200)),
    ("phone <= 200", "phone", None, D(200)),
    ("phone ≤ 200", "phone", None, D(200)),
    ("téléphone moins de 200 DT", "téléphone", None, D(200)),
    ("téléphone jusqu'à 200 DT", "téléphone", None, D(200)),
    ("téléphone jusqu’à 200 DT", "téléphone", None, D(200)),
    ("téléphone jusqu'a 200 DT", "téléphone", None, D(200)),
    ("téléphone pas plus de 200 DT", "téléphone", None, D(200)),
    ("téléphone inférieur à 200 DT", "téléphone", None, D(200)),
    ("téléphone sous 200 dinars", "téléphone", None, D(200)),
    # min words
    ("phone over 200", "phone", D(200), None),
    ("phone above 200 DT", "phone", D(200), None),
    ("phone more than 200", "phone", D(200), None),
    ("phone at least 200", "phone", D(200), None),
    ("phone from 200 DT", "phone", D(200), None),
    ("phone min 200", "phone", D(200), None),
    ("phone > 200", "phone", D(200), None),
    ("phone >= 200", "phone", D(200), None),
    ("phone ≥ 200", "phone", D(200), None),
    ("téléphone plus de 200 DT", "téléphone", D(200), None),
    ("téléphone au moins 200 DT", "téléphone", D(200), None),
    ("téléphone à partir de 200 DT", "téléphone", D(200), None),
    ("téléphone a partir de 200 DT", "téléphone", D(200), None),
    ("téléphone supérieur à 200 DT", "téléphone", D(200), None),
    ("téléphone dès 200 DT", "téléphone", D(200), None),
    # ranges
    ("phone between 100 and 300", "phone", D(100), D(300)),
    ("phone from 100 to 300 DT", "phone", D(100), D(300)),
    ("téléphone entre 100 et 300 DT", "téléphone", D(100), D(300)),
    ("téléphone de 100 à 300 DT", "téléphone", D(100), D(300)),
    ("phone 100-300 DT", "phone", D(100), D(300)),
    ("phone under 100-300", "phone", D(100), D(300)),
    ("phone between 300 and 100", "phone", D(100), D(300)),  # swapped back
    ("phone 100 DT - 300 DT", "phone", D(100), D(300)),
    # the dash alone is not a range
    ("laptop i5-1335U", "laptop i5-1335U", None, None),
    ("2-in-1 laptop", "2-in-1 laptop", None, None),
    ("usb 3-5 hub", "usb 3-5 hub", None, None),
    # bare amount with a currency is a maximum
    ("laptop 1500 DT", "laptop", None, D(1500)),
    ("laptop 1500dt", "laptop", None, D(1500)),
    ("laptop DT1500", "laptop", None, D(1500)),
    ("laptop 1500 TND", "laptop", None, D(1500)),
    ("laptop 1500 dinar", "laptop", None, D(1500)),
    ("laptop 1500 د.ت", "laptop", None, D(1500)),
    ("LAPTOP 1500 Dt", "LAPTOP", None, D(1500)),
    # a bare number is never a price
    ("iphone 15", "iphone 15", None, None),
    ("iphone 15 pro 256", "iphone 15 pro 256", None, None),
    ("", None, None, None),
    # a number with a unit is never a price, even after a price word
    ("phone under 256 GB", "phone under 256 GB", None, None),
    ("phone under 256go", "phone under 256go", None, None),
    ("phone under 2 To", "phone under 2 To", None, None),
    ("phone under 8 Mo", "phone under 8 Mo", None, None),
    ("tv under 55 pouces", "tv under 55 pouces", None, None),
    ("tv under 55\"", "tv under 55\"", None, None),
    ("laptop under 2 kg", "laptop under 2 kg", None, None),
    ("charger under 65 W", "charger under 65 W", None, None),
    ("battery over 5000 mAh", "battery over 5000 mAh", None, None),
    ("screen over 120 Hz", "screen over 120 Hz", None, None),
    ("tv under 4k tv", "tv under 4k tv", None, None),
    ("4k tv", "4k tv", None, None),
    ("4k tv under 2000 DT", "4k tv", None, D(2000)),
    # amounts
    ("laptop under 1 500 DT", "laptop", None, D(1500)),
    ("laptop under 1 500 DT", "laptop", None, D(1500)),
    ("laptop under 1 500 DT", "laptop", None, D(1500)),
    ("laptop under 2k", "laptop", None, D(2000)),
    ("laptop 2k DT", "laptop", None, D(2000)),
    ("laptop under 1.5k DT", "laptop", None, D(1500)),
    ("laptop 2k", "laptop 2k", None, None),
    ("laptop under 1.500 DT", "laptop", None, D(1500)),
    ("laptop under 1,500 DT", "laptop", None, D(1500)),
    ("phone under 199,900 DT", "phone", None, D("199.9")),
    ("phone under 99.5 DT", "phone", None, D("99.5")),
    ("phone under 0.500 DT", "phone", None, D("0.5")),
    ("phone under 0 DT", "phone", None, D(0)),
    # several bounds: the tighter one wins
    ("phone under 300 under 200", "phone", None, D(200)),
    ("phone under 200 under 300", "phone", None, D(200)),
    ("phone over 100 over 150", "phone", D(150), None),
    ("phone over 100 under 300 DT", "phone", D(100), D(300)),
    # text handling
    ("under 200 DT", None, None, D(200)),
    ("  phone   under   200 DT  ", "phone", None, D(200)),
    ("samsung under 200 DT 128 go", "samsung 128 go", None, D(200)),
    ("phone under 200 dtx", "phone dtx", None, D(200)),
]


@pytest.mark.parametrize(("query", "text", "price_min", "price_max"), CASES)
def test_parse_query(query, text, price_min, price_max):
    parsed = parse_query(query)
    assert parsed.text == text
    assert parsed.price_min == price_min
    assert parsed.price_max == price_max


def test_understood_lists_each_phrase_in_order():
    parsed = parse_query("phone over 100 DT under 300 DT")
    assert parsed.understood == ["At least 100 DT", "Up to 300 DT"]


def test_understood_is_empty_without_a_price():
    assert parse_query("iphone 15").understood == []


def test_range_is_described_once():
    assert parse_query("entre 100 et 300 DT").understood == ["Between 100 and 300 DT"]
