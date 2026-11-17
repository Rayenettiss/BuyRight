import hashlib
import re

import pytest

from app.models.enums import ChunkType
from app.services.chunking import (
    HARD_MAX_TOKENS,
    approx_tokens,
    build_chunks,
    clean_text,
    humanize_spec,
)


def _build(**overrides):
    fields = {
        "name": "Dell Inspiron 15 3520",
        "brand": "Dell",
        "category": "Laptops",
        "description": "Laptop polyvalent.",
        "specifications": {"ram_gb": 8, "storage": "512 GB SSD"},
    }
    return build_chunks(**{**fields, **overrides})


def _long_description(paragraphs: int = 4, sentences: int = 12) -> str:
    return "\n".join(
        " ".join(
            f"Sentence {p}-{i} describes one more feature of this product in detail."
            for i in range(sentences)
        )
        for p in range(paragraphs)
    )


@pytest.mark.parametrize(
    ("overrides", "types", "first_text"),
    [
        pytest.param(
            {},
            [ChunkType.IDENTITY, ChunkType.SPECS],
            "Dell Inspiron 15 3520 — Laptops\nLaptop polyvalent.",
            id="specs-and-short-description",
        ),
        pytest.param(
            {"specifications": None},
            [ChunkType.IDENTITY],
            "Dell Inspiron 15 3520 — Laptops\nLaptop polyvalent.",
            id="no-specs",
        ),
        pytest.param(
            {"specifications": {}},
            [ChunkType.IDENTITY],
            "Dell Inspiron 15 3520 — Laptops\nLaptop polyvalent.",
            id="empty-specs",
        ),
        pytest.param(
            {"brand": "Acme", "name": "Rocket"},
            [ChunkType.IDENTITY, ChunkType.SPECS],
            "Acme Rocket — Laptops\nLaptop polyvalent.",
            id="brand-added-to-header",
        ),
        pytest.param(
            {"brand": None, "name": "Rocket"},
            [ChunkType.IDENTITY, ChunkType.SPECS],
            "Rocket — Laptops\nLaptop polyvalent.",
            id="brand-none-no-double-space",
        ),
        pytest.param(
            {"description": None},
            [ChunkType.IDENTITY, ChunkType.SPECS],
            "Dell Inspiron 15 3520 — Laptops",
            id="description-none",
        ),
        pytest.param(
            {"description": "<p>Great&nbsp;laptop &amp; more</p><p>Add to cart</p>\nLivraison gratuite !"},
            [ChunkType.IDENTITY, ChunkType.SPECS],
            "Dell Inspiron 15 3520 — Laptops\nGreat laptop & more",
            id="html-and-boilerplate-removed",
        ),
    ],
)
def test_chunk_shapes(overrides, types, first_text):
    chunks = _build(**overrides)
    assert [c.chunk_type for c in chunks] == types
    assert [c.chunk_idx for c in chunks] == list(range(len(types)))
    assert chunks[0].text == first_text
    assert "  " not in "".join(c.text for c in chunks)


def test_specs_chunk_is_one_sorted_sentence_with_header():
    specs = _build(brand=None, name="TV", specifications={"size_inches": 55, "resolution": "4K", "foo_bar": 1})[1]
    assert specs.text == "TV — Specifications: Foo bar: 1, Resolution: 4K, Size: 55 inches."


@pytest.mark.parametrize(
    ("key", "value", "expected"),
    [
        ("ram_gb", 8, "RAM: 8 GB"),
        ("storage", "512 GB SSD", "Storage: 512 GB SSD"),
        ("size_inches", 55, "Size: 55 inches"),
        ("size_inches", 6.0, "Size: 6 inches"),
        ("capacity_kg", 8, "Capacity: 8 kg"),
        ("foo_bar", "x", "Foo bar: x"),
        ("nfc", True, "NFC: yes"),
        ("colors", ["black", "white"], "Colors: black, white"),
    ],
)
def test_humanize_spec(key, value, expected):
    assert humanize_spec(key, value) == expected


def test_clean_text_strips_html_entities_and_boilerplate():
    raw = (
        "<style>p {color: red}</style><div><h1>Title</h1><p>Fast &amp; light.</p>"
        "<ul><li>One</li><li>Two</li></ul><p>Ajouter au panier</p></div>"
        "<script>alert(1)</script>\n   \nFree delivery!\nAdd to cart"
    )
    assert clean_text(raw) == "Title\nFast & light.\nOne\nTwo"
    assert clean_text(None) == ""
    assert clean_text("  \n ") == ""


def test_boilerplate_inside_a_long_real_sentence_is_kept():
    text = "Livraison gratuite à Tunis pour toute commande de plus de cent dinars chez nous."
    assert clean_text(text) == text


def test_long_description_is_split_between_sentences_with_overlap():
    description = _long_description()
    chunks = _build(description=description, specifications=None)
    identity, *parts = chunks
    assert identity.chunk_type is ChunkType.IDENTITY
    assert len(parts) >= 3
    assert all(c.chunk_type is ChunkType.DESCRIPTION for c in parts)
    assert [c.chunk_idx for c in chunks] == list(range(len(chunks)))
    header = "Dell Inspiron 15 3520 — "
    sentence_re = re.compile(r"Sentence \d+-\d+ describes one more feature of this product in detail\.")
    seen: list[set[str]] = []
    for part in parts:
        assert part.text.startswith(header)
        assert approx_tokens(part.text) <= HARD_MAX_TOKENS
        body = part.text.removeprefix(header)
        found = sentence_re.findall(body)
        # only whole sentences: removing them leaves nothing but separators
        assert sentence_re.sub("", body).replace(" ", "").replace("\n", "") == ""
        seen.append(set(found))
    for before, after in zip(seen, seen[1:], strict=False):
        assert before & after, "consecutive chunks must overlap"
        assert not after <= before
    covered = set().union(*seen)
    assert covered == set(sentence_re.findall(description))


def test_identity_of_long_description_stays_within_budget():
    identity = _build(description=_long_description(), specifications=None)[0]
    assert identity.text.startswith("Dell Inspiron 15 3520 — Laptops\nSentence 0-0")
    assert approx_tokens(identity.text) <= 300
    assert identity.text.endswith(".")


def test_a_giant_sentence_is_the_only_thing_cut_mid_sentence():
    giant = " ".join(["word"] * 1500) + "."
    parts = _build(description=giant, specifications=None)[1:]
    assert len(parts) >= 4
    assert all(approx_tokens(p.text) <= HARD_MAX_TOKENS for p in parts)


def test_hashes_are_sha256_of_text_and_output_is_deterministic():
    kwargs = {"description": _long_description(), "specifications": {"b": 1, "a": 2}}
    first, second = _build(**kwargs), _build(**kwargs)
    assert first == second
    for chunk in first:
        assert chunk.content_hash == hashlib.sha256(chunk.text.encode("utf-8")).hexdigest()
    assert len({c.content_hash for c in first}) == len(first)
    # key order of the specs does not change the text
    assert _build(specifications={"a": 2, "b": 1})[1] == _build(specifications={"b": 1, "a": 2})[1]
