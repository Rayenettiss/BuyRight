"""Natural-language constraints (M7-08): the AI structures the text, the code checks
it, the filters and verdicts stay rule-based. Gemini is mocked, never the network."""

import json
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import delete, insert

from app.core.embedding import get_embedder, get_optional_qdrant
from app.core.security import create_access_token
from app.main import app
from app.models.catalog import Product, ProductOffer, Shop
from app.models.profile import Budget, Category, Income, user_shops
from app.models.search import SearchHistory
from app.models.user import User
from app.services import constraints
from app.services.constraints import (
    ConstraintSource,
    GeminiConstraintReader,
    SearchConstraints,
    get_constraint_reader,
    parser_constraints,
    understand,
)
from app.services.search import has_must_have, norm_spec

SENTENCE = "a laptop for school under 1500, 16GB RAM, not Lenovo"
CATEGORIES = ["Phones", "Laptops"]


def reader_for(body: str | None = None, *, status: int = 200, raises=None):
    """A reader whose Gemini answers *body* (the JSON text the model returns)."""

    def handler(request: httpx.Request) -> httpx.Response:
        if raises is not None:
            raise raises
        payload = {"candidates": [{"content": {"parts": [{"text": body}]}}]}
        return httpx.Response(status, json=payload)

    return GeminiConstraintReader("key", "model", 5, transport=httpx.MockTransport(handler))


def ai(**fields) -> str:
    return json.dumps(fields)


GOOD = ai(
    text="laptop for school",
    category="Laptops",
    max_price=1500,
    must_have=["16GB RAM"],
    exclude_brands=["Lenovo"],
)


@pytest.mark.parametrize(
    ("reader", "text", "expected", "source"),
    [
        (
            reader_for(GOOD),
            SENTENCE,
            SearchConstraints(
                text="laptop for school",
                category="Laptops",
                max_price=Decimal(1500),
                must_have=["16GB RAM"],
                exclude_brands=["Lenovo"],
            ),
            ConstraintSource.AI,
        ),
        (  # a brand that is not in the text is dropped
            reader_for(ai(text="laptop", include_brands=["Dell"], exclude_brands=["Lenovo"])),
            SENTENCE,
            SearchConstraints(
                text="laptop", max_price=Decimal(1500), exclude_brands=["Lenovo"]
            ),
            ConstraintSource.AI,
        ),
        (  # a price that is not in the text: the parser's one
            reader_for(ai(text="laptop", max_price=1400)),
            SENTENCE,
            SearchConstraints(text="laptop", max_price=Decimal(1500)),
            ConstraintSource.AI,
        ),
        (  # no price in the text and none in the parser: None
            reader_for(ai(text="laptop", max_price=1400)),
            "a laptop for school",
            SearchConstraints(text="laptop"),
            ConstraintSource.AI,
        ),
        (  # a category that is not in the catalog list
            reader_for(ai(text="laptop", category="Gaming PCs")),
            "a laptop",
            SearchConstraints(text="laptop"),
            ConstraintSource.AI,
        ),
        (  # words that are not in the text are not product words
            reader_for(ai(text="gaming laptop")),
            "a laptop",
            SearchConstraints(text="a laptop"),
            ConstraintSource.AI,
        ),
        (  # min above max: both from the parser
            reader_for(ai(text="laptop", min_price=2000, max_price=1500)),
            SENTENCE,
            SearchConstraints(text="laptop", max_price=Decimal(1500)),
            ConstraintSource.AI,
        ),
        (reader_for("not json"), SENTENCE, None, ConstraintSource.PARSER),
        (reader_for(ai(text="laptop", verdict="in_budget")), SENTENCE, None, ConstraintSource.PARSER),
        (reader_for("{}", status=500), SENTENCE, None, ConstraintSource.PARSER),
        (
            reader_for(raises=httpx.ReadTimeout("slow")),
            SENTENCE,
            None,
            ConstraintSource.PARSER,
        ),
        (None, SENTENCE, None, ConstraintSource.PARSER),
    ],
    ids=[
        "valid",
        "brand-not-in-text",
        "price-not-in-text",
        "price-not-in-text-no-parser",
        "unknown-category",
        "invented-words",
        "min-above-max",
        "invalid-json",
        "extra-field",
        "http-500",
        "timeout",
        "no-key",
    ],
)
def test_understand(reader, text, expected, source):
    result, got_source = understand(text, reader, CATEGORIES)

    assert got_source is source
    assert result == (expected if expected is not None else parser_constraints(text))


def test_the_parser_reading_never_invents_brands_or_specs():
    result = parser_constraints(SENTENCE)

    assert result.max_price == Decimal(1500)
    assert result.include_brands == result.exclude_brands == result.must_have == []
    assert result.category is None


def test_no_key_means_no_reader(monkeypatch):
    monkeypatch.setattr(constraints.settings, "gemini_api_key", "")

    assert get_constraint_reader() is None


def test_the_reader_asks_for_json_with_a_schema_and_the_catalog_categories():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        seen["key"] = request.headers["x-goog-api-key"]
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": GOOD}]}}]})

    reader = GeminiConstraintReader("secret", "m", 5, transport=httpx.MockTransport(handler))
    reader.read(SENTENCE, CATEGORIES)

    config = seen["body"]["generationConfig"]
    assert config["temperature"] == 0
    assert config["responseMimeType"] == "application/json"
    assert config["responseSchema"]["properties"]["category"]["enum"] == CATEGORIES
    assert seen["key"] == "secret"


# ---------- Spec matching ----------


@pytest.mark.parametrize(
    ("term", "name", "specs", "match"),
    [
        ("16GB RAM", "Laptop X", {"RAM": "16 Go"}, True),
        ("16GB RAM", "Laptop X", {"RAM": "8 Go"}, False),
        ("SSD 512GB", "Laptop X 512 Go SSD", {}, True),
        ("SSD 512GB", "Laptop X 256 Go SSD", {}, False),
        ("16GB RAM", "Laptop X", None, False),
        ("16GB RAM", "Laptop X", {"Memory": ["16 Go", "DDR4"], "RAM": "16 Go"}, True),
    ],
)
def test_must_have_matching(term, name, specs, match):
    product = SimpleNamespace(name=name, specifications=specs)

    assert has_must_have(product, [term]) is match


def test_norm_spec_joins_numbers_and_units():
    assert norm_spec("16 Go") == "16gb"
    assert norm_spec("1,5 To") == "1,5tb"
    assert norm_spec("up to 5") == "up to 5"


# ---------- API ----------

URL = "/api/v1/search"


@pytest.fixture(autouse=True)
def _no_vectors():
    app.dependency_overrides[get_optional_qdrant] = lambda: None
    app.dependency_overrides[get_embedder] = lambda: None
    yield
    for dep in (get_optional_qdrant, get_embedder, get_constraint_reader):
        app.dependency_overrides.pop(dep, None)


@pytest.fixture
def world(db):
    db.execute(delete(Product))
    laptops = Category(name="M708 Laptops")
    shop = Shop(
        name="M708 A", slug="m708-a", base_url="https://a.m708.test", domain="a.m708.test"
    )
    db.add_all([laptops, shop])
    db.flush()
    rows = [
        ("acme", "Acme Laptop", "Acme", "1200", {"RAM": "16 Go"}),
        ("lenovo", "Lenovo Laptop", "Lenovo", "900", {"RAM": "16 Go"}),
        ("dell", "Dell Laptop", "Dell", "700", {"RAM": "8 Go"}),
        ("big", "Zeta Laptop", "Zeta", "5000", {"RAM": "32 Go"}),
    ]
    for key, name, brand, price, specs in rows:
        product = Product(
            catalog_key=f"m708-{key}",
            name=name,
            brand=brand,
            category_id=laptops.id,
            specifications=specs,
            description=name,
            image_url=f"https://img.test/{key}.jpg",
        )
        db.add(product)
        db.flush()
        db.add(
            ProductOffer(
                product_id=product.id,
                shop_id=shop.id,
                external_id=f"m708-{key}",
                price=Decimal(price),
                product_url=f"https://a.m708.test/{key}",
                availability="in_stock",
            )
        )
    user = User(email="m708@example.com", password_hash="x")
    db.add(user)
    db.flush()
    db.add(Income(user_id=user.id, label="Salary", amount=Decimal("800")))
    db.add(
        Budget(
            user_id=user.id,
            starting_balance=Decimal("1000"),
            payday_day=27,
            savings=Decimal("0"),
            monthly_purchase_limit=None,
            max_instalment=Decimal("0"),
        )
    )
    db.execute(insert(user_shops).values(user_id=user.id, shop_id=shop.id))
    db.flush()
    return {"headers": {"Authorization": f"Bearer {create_access_token(user.id)}"}, "laptops": laptops}


def test_understand_endpoint_with_ai(client, world):
    body = ai(
        text="laptop for school",
        category="M708 Laptops",
        max_price=1500,
        must_have=["16GB RAM"],
        exclude_brands=["Lenovo"],
    )
    app.dependency_overrides[get_constraint_reader] = lambda: reader_for(body)

    response = client.post(
        f"{URL}/understand", headers=world["headers"], json={"text": SENTENCE}
    )

    assert response.status_code == 200
    data = response.json()
    assert data["source"] == "ai"
    assert data["text"] == "laptop for school"
    assert data["category_id"] == world["laptops"].id
    assert [c["label"] for c in data["chips"]] == [
        "M708 Laptops",
        "Up to 1500 DT",
        "Not Lenovo",
        "16GB RAM",
    ]


def test_understand_endpoint_without_ai_uses_the_parser(client, world):
    app.dependency_overrides[get_constraint_reader] = lambda: None

    response = client.post(
        f"{URL}/understand", headers=world["headers"], json={"text": SENTENCE}
    )

    data = response.json()
    assert data["source"] == "parser"
    assert [c["label"] for c in data["chips"]] == ["Up to 1500 DT"]
    assert data["exclude_brands"] == []


def test_understand_needs_authentication_and_text(client, world):
    assert client.post(f"{URL}/understand", json={"text": "x"}).status_code == 401
    r = client.post(f"{URL}/understand", headers=world["headers"], json={"text": ""})
    assert r.status_code == 422


def _search(client, world, **body):
    return client.post(URL, headers=world["headers"], json={"q": "laptop", **body})


def _brands(response):
    return sorted(item["brand"] for item in response.json()["items"])


def test_brand_filters_are_rules_and_verdicts_do_not_change(client, world):
    plain = _search(client, world, max_price=2000).json()
    excluded = _search(client, world, max_price=2000, exclude_brands=["lenovo"])
    included = _search(client, world, max_price=2000, include_brands=["ACME", "Dell"])

    assert _brands(excluded) == ["Acme", "Dell"]
    assert _brands(included) == ["Acme", "Dell"]
    by_name = {i["name"]: i for i in plain["items"]}
    for response in (excluded, included):
        for item in response.json()["items"]:
            before = by_name[item["name"]]
            assert item["verdict"] == before["verdict"]
            assert item["score"] == before["score"]


def test_must_have_filters_by_specs(client, world):
    response = _search(client, world, max_price=2000, must_have=["16GB RAM"])

    assert _brands(response) == ["Acme", "Lenovo"]


def test_history_keeps_the_label_and_reproduces_the_filters(client, world, db):
    response = _search(
        client,
        world,
        max_price=2000,
        exclude_brands=["Lenovo"],
        must_have=["16GB RAM"],
        label=SENTENCE,
    )
    search_id = response.json()["search_id"]

    saved = db.get(SearchHistory, search_id)
    assert saved.label == SENTENCE
    assert saved.query == "laptop"
    assert saved.filters["exclude_brands"] == ["Lenovo"]

    again = client.get(f"{URL}/{search_id}", headers=world["headers"])
    assert _brands(again) == ["Acme"]
