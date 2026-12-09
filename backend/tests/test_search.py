"""Keyword search with a price parser (M6-04): POST /search, GET /search/{id}.

Real Postgres; Qdrant in memory with the deterministic FakeEmbedder when a test
asks for it. The transaction deletes the seeded catalog, so the scored set is
exactly the products built here.

Money of the users: wallet 1000 DT, 800 DT on payday, no limit.
Shops: A and B (selected by the user), C (active, not selected), Closed (inactive).

  - Telephone Aurora   Phones   A 150 / B 120      → best 120
  - Phone Mid          Phones   B 600
  - Phone Titan        Phones   A 2500
  - Laptop Zenith      Laptops  A 1500
  - Ghost phone        Phones   unavailable in A
  - Closed phone       Phones   50 in the inactive shop
  - Elsewhere phone    Phones   90 in shop C (not selected)
"""

from decimal import Decimal

import pytest
from qdrant_client import QdrantClient
from sqlalchemy import delete, func, insert, select

from app.core.embedding import get_embedder, get_optional_qdrant
from app.core.security import create_access_token
from app.main import app
from app.models.catalog import Product, ProductOffer, Shop
from app.models.profile import Budget, Category, Income, user_shops
from app.models.search import SearchHistory, SearchResult
from app.models.user import User
from app.services import search as search_service
from app.services.embedder import FakeEmbedder
from app.services.indexer import index_catalog

URL = "/api/v1/search"


@pytest.fixture(autouse=True)
def _empty_catalog(db):
    db.execute(delete(Product))
    db.flush()


@pytest.fixture(autouse=True)
def _no_vectors_by_default():
    app.dependency_overrides[get_optional_qdrant] = lambda: None
    app.dependency_overrides[get_embedder] = lambda: None
    yield
    app.dependency_overrides.pop(get_optional_qdrant, None)
    app.dependency_overrides.pop(get_embedder, None)


@pytest.fixture
def catalog(db):
    phones = Category(name="M604 Phones")
    laptops = Category(name="M604 Laptops")
    shops = {
        key: Shop(
            name=f"M604 {key}",
            slug=f"m604-{key.lower()}",
            base_url=f"https://{key.lower()}.m604.test",
            domain=f"{key.lower()}.m604.test",
            is_active=key != "Closed",
        )
        for key in ("A", "B", "C", "Closed")
    }
    db.add_all([phones, laptops, *shops.values()])
    db.flush()

    def product(key, name, category, brand="Acme"):
        item = Product(
            catalog_key=f"m604-{key}",
            name=name,
            brand=brand,
            category_id=category.id,
            description=f"{name} by {brand}.",
            image_url=f"https://img.test/{key}.jpg",
        )
        db.add(item)
        db.flush()
        return item

    def offer(item, shop_key, price, availability="in_stock"):
        shop = shops[shop_key]
        db.add(
            ProductOffer(
                product_id=item.id,
                shop_id=shop.id,
                external_id=f"{item.catalog_key}-{shop.slug}",
                price=Decimal(price),
                product_url=f"https://{shop.domain}/{item.catalog_key}",
                availability=availability,
            )
        )

    aurora = product("aurora", "Telephone Aurora", phones, brand="Zorbo")
    mid = product("mid", "Phone Mid", phones)
    titan = product("titan", "Phone Titan", phones)
    laptop = product("laptop", "Laptop Zenith", laptops)
    ghost = product("ghost", "Ghost phone", phones)
    closed = product("closed", "Closed phone", phones)
    elsewhere = product("elsewhere", "Elsewhere phone", phones)
    offer(aurora, "A", "150")
    offer(aurora, "B", "120")
    offer(mid, "B", "600")
    offer(titan, "A", "2500")
    offer(laptop, "A", "1500")
    offer(ghost, "A", "30", availability="unavailable")
    offer(closed, "Closed", "50")
    offer(elsewhere, "C", "90")
    db.flush()
    return {
        "phones": phones,
        "laptops": laptops,
        "shops": shops,
        "aurora": aurora,
        "mid": mid,
        "titan": titan,
        "laptop": laptop,
    }


def _user(db, catalog, email, *, budget=True, shops=("A", "B")):
    user = User(email=email, password_hash="test-password-hash")
    db.add(user)
    db.flush()
    if budget:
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
    for key in shops:
        db.execute(insert(user_shops).values(user_id=user.id, shop_id=catalog["shops"][key].id))
    db.flush()
    return user, {"Authorization": f"Bearer {create_access_token(user.id)}"}


@pytest.fixture
def me(db, catalog):
    return _user(db, catalog, "m604-me@example.com")


def _post(client, headers, **body):
    return client.post(URL, headers=headers, json=body)


def _names(response):
    return [item["name"] for item in response.json()["items"]]


# ---------- Access and input ----------


def test_search_needs_authentication(client):
    assert client.post(URL, json={"q": "phone"}).status_code == 401
    assert client.get(f"{URL}/1").status_code == 401


def test_a_query_or_a_category_is_required(client, me):
    _, headers = me

    for body in ({}, {"q": ""}, {"q": "   "}):
        response = _post(client, headers, **body)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "SEARCH_QUERY_REQUIRED"


def test_unknown_category_is_refused(client, me):
    _, headers = me

    response = _post(client, headers, q="phone", category_id=999_999_999)

    assert response.status_code == 422
    assert response.json()["error"] == {
        "code": "CATEGORY_NOT_FOUND",
        "message": "Category not found",
        "field": "category_id",
    }


def test_explicit_min_above_max_is_refused(client, me):
    _, headers = me

    response = _post(client, headers, q="phone", min_price=500, max_price=100)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_PRICE_RANGE"


# ---------- Text and price ----------


def test_phone_under_200_dt_is_a_text_match_plus_a_price_filter(client, me):
    _, headers = me

    response = _post(client, headers, q="phone under 200 DT")

    body = response.json()
    assert response.status_code == 200
    # "Telephone Aurora" contains "phone"; the others are over 200 or out of scope.
    assert _names(response) == ["Telephone Aurora"]
    assert body["total"] == 1
    assert Decimal(body["parsed"]["price_max"]) == Decimal("200")
    assert body["parsed"]["text"] == "phone"
    assert body["parsed"]["price_min"] is None
    assert body["parsed"]["understood"] == ["Up to 200 DT"]
    assert body["query"] == "phone under 200 DT"
    assert body["items"][0]["verdict"] == "in_budget"


def test_min_price_in_the_query(client, me):
    _, headers = me

    response = _post(client, headers, q="phone over 500 DT")

    assert sorted(_names(response)) == ["Phone Mid", "Phone Titan"]


def test_range_in_the_query_is_inclusive(client, me):
    _, headers = me

    response = _post(client, headers, q="phone between 120 and 600")

    assert sorted(_names(response)) == ["Phone Mid", "Telephone Aurora"]


def test_explicit_bound_overrides_the_parsed_one(client, me):
    _, headers = me

    response = _post(client, headers, q="phone under 200 DT", max_price=700)

    assert sorted(_names(response)) == ["Phone Mid", "Telephone Aurora"]


def test_price_uses_the_best_offer_across_selected_shops(client, me):
    _, headers = me

    items = _post(client, headers, q="aurora").json()["items"]

    assert len(items) == 1
    assert Decimal(items[0]["price"]) == Decimal("120")
    assert items[0]["shop"]["slug"] == "m604-b"
    assert items[0]["offers_count"] == 2


def test_inactive_shop_unavailable_offer_and_unselected_shop_are_excluded(client, me):
    _, headers = me

    names = _names(_post(client, headers, q="phone"))

    assert "Closed phone" not in names
    assert "Ghost phone" not in names
    assert "Elsewhere phone" not in names


def test_a_user_with_no_selected_shop_gets_no_results_but_the_search_is_saved(
    client, db, catalog
):
    user, headers = _user(db, catalog, "m604-noshop@example.com", shops=())

    response = _post(client, headers, q="phone")

    assert response.status_code == 200
    assert response.json()["items"] == []
    assert response.json()["total"] == 0
    assert db.scalar(select(func.count()).where(SearchHistory.user_id == user.id)) == 1


def test_accents_and_case_are_ignored(client, me):
    _, headers = me

    assert _names(_post(client, headers, q="TÉLÉPHONE")) == ["Telephone Aurora"]


def test_brand_and_category_name_are_searched_too(client, me):
    _, headers = me

    assert _names(_post(client, headers, q="zorbo")) == ["Telephone Aurora"]
    assert _names(_post(client, headers, q="m604 laptops")) == ["Laptop Zenith"]


def test_every_word_must_match(client, me):
    _, headers = me

    assert _names(_post(client, headers, q="phone zenith")) == []


def test_stopwords_and_currency_words_are_ignored(client, me):
    _, headers = me

    response = _post(client, headers, q="un phone pour the aurora dt")

    assert _names(response) == ["Telephone Aurora"]


def test_price_only_query_matches_every_product_in_range(client, me):
    _, headers = me

    response = _post(client, headers, q="under 700 DT")

    assert sorted(_names(response)) == ["Phone Mid", "Telephone Aurora"]
    assert response.json()["parsed"]["text"] is None


# ---------- Category ----------


def test_category_filter(client, me, catalog):
    _, headers = me

    response = _post(client, headers, q="m604", category_id=catalog["laptops"].id)

    assert _names(response) == ["Laptop Zenith"]


def test_category_only_search_lists_the_category_and_is_saved(client, db, me, catalog):
    user, headers = me

    response = _post(client, headers, category_id=catalog["laptops"].id)

    assert _names(response) == ["Laptop Zenith"]
    row = db.scalar(select(SearchHistory).where(SearchHistory.user_id == user.id))
    assert row.query is None
    assert row.label == "M604 Laptops"
    assert row.category_id == catalog["laptops"].id
    assert row.result_count == 1


# ---------- Verdicts ----------


def test_every_result_carries_a_verdict_and_the_filter_works(client, me):
    _, headers = me

    everything = _post(client, headers, q="phone").json()["items"]
    by_name = {item["name"]: item["verdict"] for item in everything}
    assert by_name["Telephone Aurora"] == "in_budget"
    assert by_name["Phone Titan"] == "over_budget"
    assert all(verdict is not None for verdict in by_name.values())

    only_in_budget = _post(client, headers, q="phone", verdict=["in_budget"])
    assert {i["verdict"] for i in only_in_budget.json()["items"]} == {"in_budget"}
    assert "Phone Titan" not in _names(only_in_budget)


def test_no_budget_means_no_verdict(client, db, catalog):
    _, headers = _user(db, catalog, "m604-nobudget@example.com", budget=False)

    body = _post(client, headers, q="phone").json()

    assert body["has_budget"] is False
    assert body["items"]
    assert all(item["verdict"] is None for item in body["items"])


def test_has_budget_is_true_with_a_budget(client, me):
    _, headers = me

    assert _post(client, headers, q="phone").json()["has_budget"] is True


# ---------- Sorting and paging ----------


def test_default_sort_is_verdict_then_score_then_price(client, me):
    _, headers = me

    items = _post(client, headers, q="phone").json()["items"]

    ranks = {"in_budget": 0, "stretch": 1, "over_budget": 2}
    tiers = [ranks[item["verdict"]] for item in items]
    assert tiers == sorted(tiers)
    assert items[-1]["name"] == "Phone Titan"


def test_price_sorts(client, me):
    _, headers = me

    asc = _names(_post(client, headers, q="phone", sort="price_asc"))
    desc = _names(_post(client, headers, q="phone", sort="price_desc"))

    assert asc == ["Telephone Aurora", "Phone Mid", "Phone Titan"]
    assert desc == list(reversed(asc))


def test_relevance_sort_puts_keyword_hits_in_verdict_order(client, me):
    _, headers = me

    response = _post(client, headers, q="phone", sort="relevance")

    assert response.status_code == 200
    assert _names(response)[-1] == "Phone Titan"


def test_paging(client, me):
    _, headers = me

    page = _post(client, headers, q="phone", sort="price_asc", page=2, page_size=2).json()

    assert page["total"] == 3
    assert page["page"] == 2
    assert page["page_size"] == 2
    assert [item["name"] for item in page["items"]] == ["Phone Titan"]


# ---------- Vectors ----------


@pytest.fixture
def vectors(db, catalog):
    qdrant = QdrantClient(":memory:")
    embedder = FakeEmbedder()
    index_catalog(db, qdrant, embedder)
    app.dependency_overrides[get_optional_qdrant] = lambda: qdrant
    app.dependency_overrides[get_embedder] = lambda: embedder
    yield qdrant
    qdrant.close()


def test_semantic_hits_are_added_to_keyword_hits(client, me, vectors, monkeypatch):
    _, headers = me
    # FakeEmbedder similarities are arbitrary: accept any, so the whole indexed
    # catalog comes back from Qdrant and the filters decide.
    monkeypatch.setattr(search_service, "SEARCH_MIN_SIMILARITY", -1.0)

    names = _names(_post(client, headers, q="zzqqxx", sort="price_asc"))

    assert names == ["Telephone Aurora", "Phone Mid", "Laptop Zenith", "Phone Titan"]


def test_semantic_hits_below_the_threshold_are_dropped(client, me, vectors, monkeypatch):
    _, headers = me
    monkeypatch.setattr(search_service, "SEARCH_MIN_SIMILARITY", 2.0)  # nothing is that close

    assert _names(_post(client, headers, q="zzqqxx")) == []


def test_semantic_hits_still_respect_price_scope_and_category(
    client, me, catalog, vectors, monkeypatch
):
    _, headers = me
    monkeypatch.setattr(search_service, "SEARCH_MIN_SIMILARITY", -1.0)

    cheap = _names(_post(client, headers, q="zzqqxx under 700"))
    laptops = _names(_post(client, headers, q="zzqqxx", category_id=catalog["laptops"].id))

    assert sorted(cheap) == ["Phone Mid", "Telephone Aurora"]
    assert laptops == ["Laptop Zenith"]


def test_keyword_search_still_works_when_qdrant_is_down(client, me):
    _, headers = me

    class BrokenQdrant:
        def query_points(self, *args, **kwargs):
            raise RuntimeError("qdrant is down")

    app.dependency_overrides[get_optional_qdrant] = lambda: BrokenQdrant()
    app.dependency_overrides[get_embedder] = lambda: FakeEmbedder()

    response = _post(client, headers, q="aurora")

    assert response.status_code == 200
    assert _names(response) == ["Telephone Aurora"]


# ---------- History ----------


def test_search_is_saved_with_ranks_and_count(client, db, me):
    user, headers = me

    body = _post(client, headers, q="phone under 700 DT", sort="price_asc").json()

    row = db.get(SearchHistory, body["search_id"])
    assert row.user_id == user.id
    assert row.query == "phone under 700 DT"
    assert row.label == "phone under 700 DT"
    assert row.result_count == 2
    results = db.scalars(
        select(SearchResult).where(SearchResult.search_id == row.id).order_by(SearchResult.rank)
    ).all()
    assert [r.product.name for r in results] == ["Telephone Aurora", "Phone Mid"]
    assert [r.rank for r in results] == [1, 2]
    assert results[0].price_at_search == Decimal("120")


def test_result_count_counts_every_match_while_50_are_stored(client, db, me, catalog):
    user, headers = me
    shop = catalog["shops"]["A"]
    for i in range(55):
        item = Product(
            catalog_key=f"m604-bulk-{i}",
            name=f"Bulk widget {i}",
            category_id=catalog["phones"].id,
            image_url=f"https://img.test/bulk-{i}.jpg",
        )
        db.add(item)
        db.flush()
        db.add(
            ProductOffer(
                product_id=item.id,
                shop_id=shop.id,
                external_id=f"bulk-{i}",
                price=Decimal(10 + i),
                product_url=f"https://a.m604.test/bulk-{i}",
                availability="in_stock",
            )
        )
    db.flush()

    body = _post(client, headers, q="bulk widget", page_size=100).json()

    assert body["total"] == 55
    row = db.get(SearchHistory, body["search_id"])
    assert row.result_count == 55
    stored = db.scalar(select(func.count()).where(SearchResult.search_id == row.id))
    assert stored == 50


def test_get_search_runs_it_again_without_a_new_history_row(client, db, me):
    user, headers = me
    created = _post(client, headers, q="phone", sort="price_asc").json()
    count = lambda: db.scalar(  # noqa: E731
        select(func.count()).where(SearchHistory.user_id == user.id)
    )
    assert count() == 1

    page2 = client.get(
        f"{URL}/{created['search_id']}",
        headers=headers,
        params={"page": 2, "page_size": 2, "sort": "price_asc"},
    )

    assert page2.status_code == 200
    body = page2.json()
    assert body["search_id"] == created["search_id"]
    assert body["query"] == "phone"
    assert body["total"] == 3
    assert [item["name"] for item in body["items"]] == ["Phone Titan"]
    assert count() == 1


def test_get_search_of_a_category_only_search(client, me, catalog):
    _, headers = me
    created = _post(client, headers, category_id=catalog["laptops"].id).json()

    response = client.get(f"{URL}/{created['search_id']}", headers=headers)

    assert _names(response) == ["Laptop Zenith"]
    assert response.json()["query"] is None


def test_another_users_search_is_not_found(client, db, me, catalog):
    _, headers = me
    created = _post(client, headers, q="phone").json()
    _, other_headers = _user(db, catalog, "m604-other@example.com")

    response = client.get(f"{URL}/{created['search_id']}", headers=other_headers)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "SEARCH_NOT_FOUND"
    assert client.get(f"{URL}/999999999", headers=headers).status_code == 404


# ---------- Explain: why the list is short (rules only) ----------


def _explain_catalog(db, catalog):
    """Two Laptops with "rtx 2050" under 3500 and one "rtx 4060" above it."""
    shop = catalog["shops"]["A"]

    def add(key, name, price, category):
        item = Product(
            catalog_key=f"m604x-{key}", name=name, brand="Acme", category_id=category.id,
            description=name, image_url=f"https://img.test/{key}.jpg",
        )
        db.add(item)
        db.flush()
        db.add(
            ProductOffer(
                product_id=item.id, shop_id=shop.id, external_id=f"m604x-{key}", price=Decimal(price),
                product_url=f"https://a.m604.test/{key}", availability="in_stock",
            )
        )

    add("l2050", "Laptop Acme RTX 2050", "2400", catalog["laptops"])
    add("l3050", "Laptop Acme RTX 3050", "3100", catalog["laptops"])
    add("l4060a", "Laptop Acme RTX 4060", "4200", catalog["laptops"])
    add("l4060b", "Laptop Acme RTX 4060 Pro", "5000", catalog["laptops"])
    add("p4060", "Phone Acme 4060", "900", catalog["phones"])
    db.flush()


def _fresh_explain(db, me, **kwargs):
    """Runs a search of freshly read products (mode "new", no live read started)."""
    from datetime import UTC, datetime

    from app.schemas.search import SearchMode

    for offer in db.scalars(select(ProductOffer)):
        offer.last_checked_at = datetime.now(UTC)
    db.flush()
    return search_service.run_search(db, me[0], mode=SearchMode.NEW, **kwargs)


def test_explain_names_the_query_word_no_result_holds_and_counts_the_ones_above_the_cap(
    db, me, catalog
):
    _explain_catalog(db, catalog)
    outcome = _fresh_explain(db, me, q="programming laptop rtx 4060", max_price=Decimal("3500"), min_similarity=0.5)
    explain = outcome.explain
    # "programming" is a generic word: not reported. "4060" is in no result under the cap.
    assert explain.missing_words == ["4060"]
    assert explain.above_cap_count == 2
    assert explain.above_cap_min_price == Decimal("4200")
    assert explain.above_cap_max_price == Decimal("5000")
    assert explain.read_count is not None and explain.read_count >= 5
    names = [item.product.name for item in outcome.items]
    assert names and all("4060" not in name for name in names)


def test_explain_has_no_missing_word_when_every_word_is_found(db, me, catalog):
    _explain_catalog(db, catalog)
    explain = _fresh_explain(db, me, q="laptop rtx", max_price=Decimal("3500")).explain
    assert explain.missing_words == []
    # Without missing words, every matching product above the cap is counted.
    assert explain.above_cap_count == 2


def test_explain_without_a_cap_has_nothing_above_it(db, me, catalog):
    _explain_catalog(db, catalog)
    explain = _fresh_explain(db, me, q="laptop rtx 4060", price_cap=search_service.PriceCap(None, "none")).explain
    assert explain.missing_words == []
    assert explain.above_cap_count == 0
    assert explain.above_cap_max_price is None


def test_explain_checks_the_category_filter_too(db, me, catalog):
    _explain_catalog(db, catalog)
    # The phone holding "4060" is outside the Laptops category: not a result, not counted.
    outcome = _fresh_explain(
        db, me, q="rtx 4060", category_id=catalog["laptops"].id, max_price=Decimal("3500"),
        min_similarity=0.3,
    )
    assert outcome.explain.missing_words == ["4060"]
    assert outcome.explain.above_cap_count == 2
    assert all("Phone" not in item.product.name for item in outcome.items)


def test_explain_looks_in_the_specifications(db, me, catalog):
    _explain_catalog(db, catalog)
    item = db.scalar(select(Product).where(Product.catalog_key == "m604x-l2050"))
    item.specifications = {"GPU": "RTX 4060"}
    db.flush()
    explain = _fresh_explain(db, me, q="laptop 4060", max_price=Decimal("3500"), min_similarity=0.3).explain
    assert explain.missing_words == []


def _breakdown_sum(explain):
    return (
        (explain.other_category_count or 0)
        + explain.excluded_by_filters_count
        + explain.above_cap_count
        + explain.not_close_enough_count
        + explain.hidden_by_verdict_count
        + (explain.shown_count or 0)
    )


def test_breakdown_adds_up_with_category_cap_and_low_relevance(db, me, catalog):
    _explain_catalog(db, catalog)
    outcome = _fresh_explain(
        db, me, q="laptop rtx", category_id=catalog["laptops"].id, max_price=Decimal("3500"),
        min_similarity=0.5,
    )
    explain = outcome.explain
    assert explain.other_category_count >= 1  # the phone and the catalog's other categories
    assert explain.above_cap_count == 2 and explain.above_cap_total >= 2
    assert explain.shown_count == outcome.total == 2
    assert explain.excluded_by_filters_count == 0
    assert _breakdown_sum(explain) == explain.read_count


def test_breakdown_counts_unrelated_products_as_not_close_enough(db, me, catalog):
    _explain_catalog(db, catalog)
    outcome = _fresh_explain(db, me, q="laptop rtx", max_price=Decimal("3500"), min_similarity=0.5)
    explain = outcome.explain
    assert explain.other_category_count == 0
    assert explain.not_close_enough_count >= 1  # the phone: not a laptop
    assert explain.shown_count == outcome.total
    assert _breakdown_sum(explain) == explain.read_count


def test_breakdown_counts_brand_and_minimum_price_filters_once(db, me, catalog):
    _explain_catalog(db, catalog)
    outcome = _fresh_explain(
        db, me, q="laptop rtx", max_price=Decimal("3500"), min_price=Decimal("3000"),
        exclude_brands=["Acme"], min_similarity=0.5,
    )
    explain = outcome.explain
    assert explain.excluded_by_filters_count >= 4  # every Acme product
    assert explain.shown_count == 0
    assert _breakdown_sum(explain) == explain.read_count


def test_breakdown_is_empty_outside_mode_new(db, me, catalog):
    _explain_catalog(db, catalog)
    explain = search_service.run_search(db, me[0], q="laptop rtx").explain
    assert explain.read_count is None and explain.shown_count is None


def test_explain_is_in_the_post_and_get_responses_without_a_new_row(client, db, me, catalog):
    _explain_catalog(db, catalog)
    first = _post(client, me[1], q="laptop rtx", max_price=3500).json()
    assert first["explain"]["missing_words"] == []
    assert first["explain"]["above_cap_count"] == 2
    rows = db.scalar(select(func.count()).select_from(SearchHistory))
    again = client.get(f"{URL}/{first['search_id']}", headers=me[1]).json()
    assert again["explain"]["above_cap_count"] == 2
    assert db.scalar(select(func.count()).select_from(SearchHistory)) == rows


def test_filters_return_the_constraints_so_the_same_search_can_run_again(client, db, me, catalog):
    _explain_catalog(db, catalog)
    first = _post(
        client, me[1], q="laptop", category_id=catalog["laptops"].id, include_brands=["Acme"],
        must_have=["rtx"], max_price=3500,
    ).json()
    for body in (first, client.get(f"{URL}/{first['search_id']}", headers=me[1]).json()):
        filters = body["filters"]
        assert filters["category_id"] == catalog["laptops"].id
        assert filters["include_brands"] == ["Acme"]
        assert filters["must_have"] == ["rtx"]
