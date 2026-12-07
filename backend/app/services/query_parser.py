"""Price parser for search queries (M6-04, rule 30).

Turns "phone under 200 DT" into the text "phone" and a maximum price of 200.
Pure: no database, no network. English and French, "DT" / "TND" / "dinar".

Rules of thumb (see the tests for the full table):
  - A bound needs a price word ("under", "moins de"...) or a currency ("1500 DT").
  - A bare number is never a price ("iphone 15").
  - A number followed by a unit is never a price ("under 256 GB", "55 pouces").
  - "2k" means 2000 only next to a price word or a currency ("4k tv" stays text).
  - "1.500" is 1500 when the integer part is below 10, "199,900" is 199.9 otherwise.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

SPACES = "   "
SENTINEL = "\x00"  # replaces a matched phrase while the other patterns run

_LETTER = r"[^\W\d_]"
_ALNUM = r"[^\W_]"

MAX_WORDS = (
    "under",
    "below",
    "less than",
    "maximum",
    "max",
    "up to",
    "at most",
    "moins de",
    r"jusqu['’]?(?:à|a)",
    "pas plus de",
    r"inf[ée]rieur(?:e)? [àa]",
    "sous",
)
MIN_WORDS = (
    "over",
    "above",
    "more than",
    "at least",
    "from",
    "minimum",
    "min",
    "plus de",
    "au moins",
    r"[àa] partir de",
    r"sup[ée]rieur(?:e)? [àa]",
    "dès",
)
MAX_SYMBOLS = ("<=", "≤", "<")
MIN_SYMBOLS = (">=", "≥", ">")

CURRENCY = rf"(?:tnd|dt|dinars?|د\.ت)(?!{_LETTER})"
UNIT = rf"(?:go|gb|to|tb|mo|mb|pouces?|inch(?:es)?|kg|g|w|mah|hz|\"|”)(?!{_LETTER})"
# "4k tv", "8k monitor": the k is a resolution, not a thousand.
K_TECH = (
    r"(?:tv|uhd|hdr|ultra|oled|qled|monitor|moniteur|screen|display|écran|ecran"
    r"|resolution|résolution|video|vidéo)"
)
NUMBER = rf"(?:\d{{1,3}}(?:[{SPACES}]\d{{3}})+|\d+)(?:[.,]\d+)?"


def _alternatives(words: tuple[str, ...], symbols: tuple[str, ...]) -> str:
    named = "|".join(w.replace(" ", r"\s+") for w in words)
    sym = "|".join(re.escape(s) for s in symbols)
    return rf"(?:(?<!{_LETTER})(?:{named})(?!{_LETTER})|{sym})"


_MAX = _alternatives(MAX_WORDS, MAX_SYMBOLS)
_MIN = _alternatives(MIN_WORDS, MIN_SYMBOLS)


def _money(i: int, *, unit_after: bool = True) -> str:
    """An amount with an optional currency before or after, group names end in *i*."""
    unit_guard = rf"(?!\s?{UNIT})" if unit_after else ""
    return (
        rf"(?:(?P<pc{i}>{CURRENCY})\s*)?"
        rf"(?P<n{i}>{NUMBER})"
        rf"(?P<k{i}>k(?!{_LETTER})(?!\s*{K_TECH}(?!{_LETTER})))?"
        rf"{unit_guard}"
        rf"(?:\s*(?P<sc{i}>{CURRENCY}))?"
        rf"(?!{_ALNUM})"
    )


_START = r"(?<![\w.,])"
_FLAGS = re.IGNORECASE

_PATTERNS = {
    "between": re.compile(
        rf"(?<!{_LETTER})(?:between|entre)\s+{_money(1)}\s+(?:and|et)\s+{_money(2)}", _FLAGS
    ),
    "from_to": re.compile(
        rf"(?<!{_LETTER})from\s+{_money(1, unit_after=False)}\s+(?:to|-)\s+{_money(2)}", _FLAGS
    ),
    "de_a": re.compile(
        rf"(?<!{_LETTER})(?:de|du)\s+{_money(1)}\s+(?:[àa]|au)\s+{_money(2)}", _FLAGS
    ),
    "dash": re.compile(
        rf"{_START}(?:(?P<w>{_MAX}|{_MIN})\s*)?{_money(1)}\s*[-–—]\s*{_money(2)}", _FLAGS
    ),
    "max": re.compile(rf"(?P<w>{_MAX})\s*{_money(1)}", _FLAGS),
    "min": re.compile(rf"(?P<w>{_MIN})\s*{_money(1)}", _FLAGS),
    "bare": re.compile(rf"{_START}{_money(1)}", _FLAGS),
}
_ORDER = ("between", "from_to", "de_a", "dash", "max", "min", "bare")


@dataclass
class ParsedQuery:
    text: str | None
    price_min: Decimal | None = None
    price_max: Decimal | None = None
    understood: list[str] = field(default_factory=list)


def _amount(raw: str, k: str | None) -> Decimal:
    digits = re.sub(rf"[{SPACES}]", "", raw)
    match = re.fullmatch(r"(\d+)(?:([.,])(\d+))?", digits)
    assert match is not None  # NUMBER guarantees the shape
    whole, _, frac = match.groups()
    if frac and len(frac) == 3 and int(whole) < 10 and not whole.startswith("0"):
        value = Decimal(whole + frac)  # "1.500" is 1500
    elif frac:
        value = Decimal(f"{whole}.{frac}")
    else:
        value = Decimal(whole)
    return value * 1000 if k else value


def _fmt(value: Decimal) -> str:
    return format(value.normalize(), "f")


def _has_currency(match: re.Match[str], *indexes: int) -> bool:
    return any(match.group(f"{p}{i}") for i in indexes for p in ("pc", "sc"))


def parse_query(text: str) -> ParsedQuery:
    """Splits *text* into a text part and price bounds (inclusive)."""
    work = text
    found: list[tuple[int, str]] = []  # (position, explanation)
    mins: list[Decimal] = []
    maxs: list[Decimal] = []

    for name in _ORDER:
        pattern = _PATTERNS[name]
        spans: list[tuple[int, int]] = []
        for match in pattern.finditer(work):
            gd = match.groupdict()
            w = gd.get("w")

            if name in ("between", "from_to", "de_a", "dash"):
                if name == "de_a" and not _has_currency(match, 1, 2):
                    continue
                if name == "dash" and not (w or _has_currency(match, 1, 2)):
                    continue
                a = _amount(match.group("n1"), match.group("k1"))
                b = _amount(match.group("n2"), match.group("k2"))
                low, high = min(a, b), max(a, b)  # a swapped range is swapped back
                mins.append(low)
                maxs.append(high)
                found.append((match.start(), f"Between {_fmt(low)} and {_fmt(high)} DT"))
            elif name == "bare":
                if not _has_currency(match, 1):
                    continue  # a bare number is never a price
                value = _amount(match.group("n1"), match.group("k1"))
                maxs.append(value)
                found.append((match.start(), f"Up to {_fmt(value)} DT"))
            else:
                value = _amount(match.group("n1"), match.group("k1"))
                if name == "min":
                    mins.append(value)
                    found.append((match.start(), f"At least {_fmt(value)} DT"))
                else:
                    maxs.append(value)
                    found.append((match.start(), f"Up to {_fmt(value)} DT"))
            spans.append(match.span())

        for start, end in reversed(spans):
            work = work[:start] + SENTINEL * (end - start) + work[end:]

    remainder = " ".join(work.replace(SENTINEL, " ").split()) or None
    found.sort()
    return ParsedQuery(
        text=remainder,
        price_min=max(mins) if mins else None,
        price_max=min(maxs) if maxs else None,
        understood=[label for _, label in found],
    )
