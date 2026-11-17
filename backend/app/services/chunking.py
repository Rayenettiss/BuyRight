"""Turn a product into embeddable text chunks (pure functions: no DB, no network).

A product gives up to three kinds of chunk, always in the same order:

* ``identity`` (chunk_idx 0, always): header + category + the description when
  it fits the identity budget, otherwise only its first sentences.
* ``specs`` (chunk_idx 1, only if the product has specifications): the
  specifications rewritten as one readable sentence.
* ``description`` (next indexes, only for long descriptions): the whole cleaned
  description cut on paragraph then sentence boundaries, with some overlap.

Every chunk starts with the header ``"{brand} {name} — "`` so that a chunk read
alone still says which product it belongs to.

Token counts are approximated as ``len(text) / 4`` (rounded up): good enough to
size chunks without loading a tokenizer, and the same for every model.
"""

import hashlib
import html
import re
from dataclasses import dataclass

from app.models.enums import ChunkType

# Token budgets (approximate, see approx_tokens). Every limit includes the header.
TARGET_MAX_TOKENS = 300  # a description chunk is filled up to this size...
HARD_MAX_TOKENS = 400  # ...and never goes over this one
OVERLAP_RATIO = 0.15  # share of a chunk repeated at the start of the next one
IDENTITY_MAX_TOKENS = 300  # a description that fits this budget stays in identity
MIN_BODY_TOKENS = 100  # lower bound of the text budget when the header is huge

# Lines made only of shop furniture are dropped (checked on short lines only).
BOILERPLATE_PHRASES = (
    "ajouter au panier",
    "add to cart",
    "add to basket",
    "livraison gratuite",
    "free delivery",
    "free shipping",
    "acheter maintenant",
    "buy now",
    "en stock",
    "in stock",
)
BOILERPLATE_MAX_LINE_CHARS = 60

_SCRIPT_RE = re.compile(r"<(script|style)\b.*?</\1\s*>", re.IGNORECASE | re.DOTALL)
_BLOCK_END_RE = re.compile(r"<\s*/?\s*(br|p|div|li|ul|ol|h[1-6]|tr)\b[^>]*>", re.IGNORECASE)
_TAG_RE = re.compile(r"<[^>]+>")
_SPACES_RE = re.compile(r"[^\S\n]+")
_SENTENCE_END_RE = re.compile(r"(?<=[.!?…])\s+")


@dataclass(frozen=True)
class Chunk:
    chunk_idx: int
    chunk_type: ChunkType
    text: str
    content_hash: str


def approx_tokens(text: str) -> int:
    """Rough token count: one token is about four characters."""
    return -(-len(text) // 4)


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def clean_text(raw: str | None) -> str:
    """Strip HTML, entities and shop boilerplate; keep one paragraph per line."""
    if not raw:
        return ""
    text = _SCRIPT_RE.sub(" ", raw)
    text = _BLOCK_END_RE.sub("\n", text)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text).replace("\xa0", " ")
    lines = []
    for line in text.splitlines():
        line = _SPACES_RE.sub(" ", line).strip()
        if line and not _is_boilerplate(line):
            lines.append(line)
    return "\n".join(lines)


def _is_boilerplate(line: str) -> bool:
    if len(line) > BOILERPLATE_MAX_LINE_CHARS:
        return False
    plain = line.casefold().strip(" .!:-–—*•·|")
    return any(plain.startswith(phrase) for phrase in BOILERPLATE_PHRASES)


# --- specifications -------------------------------------------------------

_ACRONYMS = {
    "ram": "RAM", "cpu": "CPU", "gpu": "GPU", "os": "OS", "usb": "USB",
    "hdmi": "HDMI", "nfc": "NFC", "led": "LED", "oled": "OLED", "qled": "QLED",
    "hdr": "HDR", "ssd": "SSD", "hdd": "HDD", "ai": "AI", "tv": "TV",
}  # fmt: skip
_UNIT_SUFFIXES = {
    "gb": "GB", "tb": "TB", "mb": "MB", "inches": "inches", "inch": "inches",
    "kg": "kg", "mah": "mAh", "mp": "MP", "hz": "Hz", "ghz": "GHz", "w": "W",
    "wh": "Wh", "cm": "cm", "mm": "mm",
}  # fmt: skip


def humanize_spec(key: str, value: object) -> str:
    """``("ram_gb", 8)`` -> ``"RAM: 8 GB"``; unknown keys become ``"Foo bar: x"``."""
    words = [w for w in re.split(r"[_\s]+", str(key).strip()) if w]
    unit = ""
    if len(words) > 1 and words[-1].casefold() in _UNIT_SUFFIXES:
        unit = _UNIT_SUFFIXES[words.pop().casefold()]
    words = [_ACRONYMS.get(w.casefold(), w.casefold()) for w in words]
    label = " ".join(words)
    label = label[:1].upper() + label[1:]
    rendered = _render_value(value)
    return f"{label}: {rendered} {unit}".rstrip() if unit else f"{label}: {rendered}"


def _render_value(value: object) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, list | tuple):
        return ", ".join(_render_value(v) for v in value)
    if isinstance(value, dict):
        return ", ".join(
            humanize_spec(k, v) for k, v in sorted(value.items()) if v is not None
        )
    return str(value).strip()


def specs_sentence(specifications: dict) -> str:
    """All the specifications as one sentence, keys sorted so the text is stable."""
    items = [
        humanize_spec(key, value)
        for key, value in sorted(specifications.items(), key=lambda kv: str(kv[0]))
        if value is not None and str(value).strip() != ""
    ]
    return "Specifications: " + ", ".join(items) + "." if items else ""


# --- description splitting ------------------------------------------------


def _sentences(text: str) -> list[tuple[str, bool]]:
    """(sentence, starts_a_paragraph) pairs: paragraphs first, then sentences."""
    out: list[tuple[str, bool]] = []
    for paragraph in text.split("\n"):
        for i, sentence in enumerate(_SENTENCE_END_RE.split(paragraph.strip())):
            if sentence.strip():
                out.append((sentence.strip(), i == 0))
    return out


def _fit_sentence(sentence: str, max_tokens: int) -> list[str]:
    """A sentence over the hard limit is the one case cut (on word boundaries)."""
    if approx_tokens(sentence) <= max_tokens:
        return [sentence]
    pieces: list[str] = []
    current = ""
    for word in sentence.split(" "):
        candidate = f"{current} {word}".strip()
        if current and approx_tokens(candidate) > max_tokens:
            pieces.append(current)
            current = word
        else:
            current = candidate
    if current:
        pieces.append(current)
    return pieces


def _join(sentences: list[tuple[str, bool]]) -> str:
    text = ""
    for i, (sentence, new_paragraph) in enumerate(sentences):
        text += sentence if i == 0 else ("\n" if new_paragraph else " ") + sentence
    return text


def split_description(text: str, body_budget: int) -> list[str]:
    """Cut a cleaned description into pieces of about ``body_budget`` tokens.

    Cuts only between sentences (paragraphs first), except for a single sentence
    longer than the hard limit. Each piece after the first starts with the last
    sentence(s) of the previous one (about 15% overlap).
    """
    hard_budget = body_budget + (HARD_MAX_TOKENS - TARGET_MAX_TOKENS)
    sentences: list[tuple[str, bool]] = []
    for sentence, new_paragraph in _sentences(text):
        for j, piece in enumerate(_fit_sentence(sentence, body_budget)):
            sentences.append((piece, new_paragraph and j == 0))

    groups: list[list[tuple[str, bool]]] = []
    current: list[tuple[str, bool]] = []
    used = 0
    for item in sentences:
        cost = approx_tokens(item[0]) + 1
        if current and used + cost > body_budget:
            groups.append(current)
            current, used = [], 0
        current.append(item)
        used += cost
    if current:
        groups.append(current)

    overlap_budget = max(1, int(body_budget * OVERLAP_RATIO))
    overlap_cap = body_budget // 3

    def overlap_of(group: list[tuple[str, bool]]) -> list[tuple[str, bool]]:
        taken: list[tuple[str, bool]] = []
        total = 0
        for item in reversed(group[1:]):  # never repeat a whole group
            cost = approx_tokens(item[0]) + 1
            if total + cost > overlap_budget and taken:
                break
            if total + cost > overlap_cap:
                break
            taken.insert(0, item)
            total += cost
            if total >= overlap_budget:
                break
        return taken

    # A tiny last piece is folded into the previous one when it still fits.
    def size(group: list[tuple[str, bool]]) -> int:
        return sum(approx_tokens(s) + 1 for s, _ in group)

    if len(groups) > 1 and size(groups[-1]) < MIN_BODY_TOKENS // 2:
        if size(groups[-2]) + size(groups[-1]) + overlap_cap <= hard_budget:
            groups[-2].extend(groups.pop())

    pieces = []
    for i, group in enumerate(groups):
        lead = overlap_of(groups[i - 1]) if i else []
        pieces.append(_join(lead + group))
    return pieces


# --- chunk builder --------------------------------------------------------


def chunk_header(name: str, brand: str | None) -> str:
    name = name.strip()
    brand = (brand or "").strip()
    if not brand or name.casefold().startswith(brand.casefold()):
        return f"{name} — "  # "Dell Inspiron" is not repeated as "Dell Dell Inspiron"
    return f"{brand} {name} — "


def build_chunks(
    *,
    name: str,
    brand: str | None,
    category: str | None,
    description: str | None,
    specifications: dict | None,
) -> list[Chunk]:
    """The chunks of one product: identity (0), specs (1 if any), descriptions."""
    header = chunk_header(name, brand)
    category = (category or "").strip()
    cleaned = clean_text(description)
    head_len = approx_tokens(header)
    body_budget = max(MIN_BODY_TOKENS, TARGET_MAX_TOKENS - head_len)

    def identity_text(desc: str) -> str:
        parts = [p for p in (category, desc) if p]
        return header + ("\n".join(parts) if desc else "".join(parts))

    identity = identity_text(cleaned)
    needs_description_chunks = approx_tokens(identity) > IDENTITY_MAX_TOKENS
    if needs_description_chunks:
        # Identity keeps only the opening sentences of the description.
        lead: list[tuple[str, bool]] = []
        budget = IDENTITY_MAX_TOKENS - head_len - approx_tokens(category) - 2
        for item in _sentences(cleaned):
            if approx_tokens(_join([*lead, item])) > budget:
                break
            lead.append(item)
        identity = identity_text(_join(lead))

    texts: list[tuple[ChunkType, str]] = [(ChunkType.IDENTITY, identity)]
    if isinstance(specifications, dict):
        sentence = specs_sentence(specifications)
        if sentence:
            texts.append((ChunkType.SPECS, header + sentence))
    if needs_description_chunks:
        texts.extend(
            (ChunkType.DESCRIPTION, header + piece)
            for piece in split_description(cleaned, body_budget)
        )
    return [
        Chunk(idx, chunk_type, text, content_hash(text))
        for idx, (chunk_type, text) in enumerate(texts)
    ]
