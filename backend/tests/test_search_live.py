"""Search form filters and the live search: mode, shops, match, price cap, job.

Real Postgres on the rolled-back ``db`` fixture (fixtures of test_search.py); the
shops are never read: ``run_scan_job`` is replaced by a recorder, and the runner
tests use fake adapters (the committed-data pattern of test_scan_parallel.py).
"""
# ruff: noqa: F811

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, select, update
from test_search import (  # noqa: F401  (fixtures and helpers of the search tests)
    URL,
    _empty_catalog,
    _names,
    _no_vectors_by_default,
    _post,
    _user,
    catalog,
    me,
    vectors,
)

from app.core.config import settings
from app.core.db import SessionLocal
from app.models.catalog import Product, ProductOffer, Shop
from app.models.jobs import JobKind, JobStatus, ScrapeJob, ShopTask, ShopTaskStatus
from app.models.profile import Category
from app.models.search import SearchHistory, SearchResult
from app.models.user import User
from app.schemas.search import LiveScanStatus, MatchMode, SearchMode
from app.services import jobs as jobs_service
from app.services import scan_runner
from app.services import search as search_service
from app.services.scan_runner import ScanOptions, run_scan_job
from scripts.adapters.base import CatalogOffer, CatalogProduct

JOBS = "/api/v1/jobs"


@pytest.fixture
def live_on(monkeypatch, catalog):
    """Live reading on; shops A, B, C have a reader; run_scan_job is recorded."""
    monkeypatch.setattr(settings, "scan_mode", "live")
    for key in ("a", "b", "c"):
        monkeypatch.setitem(scan_runner.ADAPTERS, f"m604-{key}", ("x", "Y"))
    started: list[int] = []
    monkeypatch.setattr("app.routers.search.run_scan_job", started.append)
    return started


def _fresh(db, catalog):
    """Every offer of the catalog was read a minute ago."""
    db.execute(update(ProductOffer).values(last_checked_at=datetime.now(UTC) - timedelta(minutes=1)))
    db.flush()


def _shop_ids(catalog, *keys):
    return [catalog["shops"][k].id for k in keys]


# ---------- live_scan_decision ----------

DECISION_ROWS = [
    # mode, scan_mode, words, shops, running, expected
    (SearchMode.EXISTING, "live", True, [1], False, LiveScanStatus.OFF),
    (SearchMode.NEW, "catalog", True, [1], False, LiveScanStatus.OFF),
    (SearchMode.NEW, "live", False, [1], False, LiveScanStatus.UNAVAILABLE),
    (SearchMode.NEW, "live", True, [], False, LiveScanStatus.UNAVAILABLE),
    (SearchMode.NEW, "live", True, [1], True, LiveScanStatus.BUSY),
    (SearchMode.NEW, "live", True, [1, 2], False, LiveScanStatus.STARTED),
    # precedence: OFF beats UNAVAILABLE beats BUSY
    (SearchMode.EXISTING, "catalog", False, [], True, LiveScanStatus.OFF),
    (SearchMode.NEW, "live", False, [], True, LiveScanStatus.UNAVAILABLE),
]


@pytest.mark.parametrize("mode,scan_mode,words,shops,running,expected", DECISION_ROWS)
def test_live_scan_decision(mode, scan_mode, words, shops, running, expected):
    assert (
        search_service.live_scan_decision(
            mode=mode,
            scan_mode=scan_mode,
            has_words=words,
            scannable_shop_ids=shops,
            running=running,
        )
        is expected
    )


# ---------- match mode ----------


def _item(name):
    product = SimpleNamespace(id=1, name=name, brand=None, category=SimpleNamespace(name="Gadgets"))
    return SimpleNamespace(product=product)


@pytest.mark.parametrize(
    "match,name,sim,threshold,kept",
    [
        (MatchMode.EXACT, "Phone Aurora", 0.0, 0.5, True),  # the word is there
        (MatchMode.EXACT, "Handset Aurora", 0.9, 0.5, False),  # semantic-only: dropped
        (MatchMode.SIMILAR, "Handset Aurora", 0.6, 0.5, True),
        (MatchMode.SIMILAR, "Handset Aurora", 0.6, 0.7, False),
    ],
)
def test_match_modes(monkeypatch, match, name, sim, threshold, kept):
    monkeypatch.setattr(search_service, "semantic_similarities", lambda *a: {1: sim})

    found = search_service.match_text([_item(name)], "phone", None, None, None, match, threshold)

    assert (1 in found) is kept


def test_partial_words_rank_below_full_matches_and_follow_the_threshold(monkeypatch):
    monkeypatch.setattr(search_service, "semantic_similarities", lambda *a: None)
    full, half = _item("Phone Aurora Max"), _item("Phone Aurora Zed")
    half.product.id = 2

    found = search_service.match_text(
        [full, half], "phone aurora max", None, None, None, MatchMode.SIMILAR, 0.5, partial_words=True
    )
    stricter = search_service.match_text(
        [full, half], "phone aurora max", None, None, None, MatchMode.SIMILAR, 0.9, partial_words=True
    )

    assert found[1] >= 1.0 and 0.5 <= found[2] < 1.0
    assert set(stricter) == {1}


@pytest.mark.parametrize(
    "match,name,query,kept,score",
    [
        # generic words leave the ratio: laptop + rtx = 2 of 3 words, not 2 of 4
        (MatchMode.SIMILAR, "Laptop RTX Pro", "programming laptop rtx 4060", True, 2 / 3 * 0.99),
        (MatchMode.SIMILAR, "Laptop RTX 4060", "programming laptop rtx 4060", True, 1.0),
        (MatchMode.EXACT, "Laptop RTX 4060", "best programming laptop rtx 4060", True, 1.0),
        (MatchMode.EXACT, "Laptop RTX Pro", "programming laptop rtx 4060", False, None),
        (MatchMode.SIMILAR, "Laptop Aurora", "programming laptop rtx 4060", False, None),  # 1/3
        # a query made only of generic words still matches by its own words
        (MatchMode.EXACT, "Best Programming Book", "best programming", True, 1.0),
        (MatchMode.EXACT, "Aurora Laptop", "best programming", False, None),
        (MatchMode.SIMILAR, "Best Aurora Laptop", "best programming", False, None),  # 1/2 words: 0.495 < 0.5
    ],
)
def test_generic_words_do_not_weigh_in_the_match(monkeypatch, match, name, query, kept, score):
    monkeypatch.setattr(search_service, "semantic_similarities", lambda *a: None)

    found = search_service.match_text(
        [_item(name)], query, None, None, None, match, 0.5, partial_words=True
    )

    assert (1 in found) is kept
    if kept:
        assert found[1] == pytest.approx(score)


# ---------- POST /search: filters ----------


def test_shop_choice_replaces_the_users_shops(client, me, catalog):
    _, headers = me
    c = catalog["shops"]["C"].id

    default = _post(client, headers, q="elsewhere")
    chosen = _post(client, headers, q="elsewhere", shop_ids=[c])

    assert _names(default) == []
    assert _names(chosen) == ["Elsewhere phone"]
    assert chosen.json()["filters"]["shop_ids"] == [c]


@pytest.mark.parametrize("key", ["unknown", "inactive"])
def test_invalid_shop_ids_are_refused(client, me, catalog, key):
    _, headers = me
    bad = 999_999_999 if key == "unknown" else catalog["shops"]["Closed"].id

    response = _post(client, headers, q="phone", shop_ids=[bad])

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_SHOP_IDS"


def test_empty_shop_list_is_refused(client, me):
    _, headers = me

    response = _post(client, headers, q="phone", shop_ids=[])

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "NO_SHOP_SELECTED"


def test_exact_match_hides_semantic_hits(client, me, vectors, monkeypatch):
    _, headers = me
    monkeypatch.setattr(search_service, "SEARCH_MIN_SIMILARITY", -1.0)

    similar = _post(client, headers, q="zzqqxx", match="similar")
    exact = _post(client, headers, q="zzqqxx", match="exact")

    assert len(_names(similar)) == 4
    assert _names(exact) == []
    assert exact.json()["filters"]["match"] == "exact"


def test_threshold_is_validated(client, me):
    _, headers = me

    assert _post(client, headers, q="phone", min_similarity=0.1).status_code == 422
    assert _post(client, headers, q="phone", min_similarity=0.99).status_code == 422


# ---------- Price cap ----------


def test_without_a_mode_nothing_changes_and_no_cap_is_added(client, me):
    _, headers = me

    body = _post(client, headers, q="phone").json()

    assert body["filters"]["mode"] == "existing"
    assert body["filters"]["max_price_source"] == "none"
    assert body["filters"]["max_price_used"] is None
    assert body["live"]["status"] == "off"
    assert "Phone Titan" in [i["name"] for i in body["items"]]


def test_missing_max_price_becomes_what_the_user_can_spend_now(client, me):
    user, headers = me
    from app.services.search import spendable_now

    expected = spendable_now(user)
    body = _post(client, headers, q="phone", mode="existing").json()

    assert expected is not None and expected > 0
    assert body["filters"]["max_price_source"] == "spendable_now"
    assert Decimal(body["filters"]["max_price_used"]) == expected
    assert all(Decimal(i["price"]) <= expected for i in body["items"] if i.get("price"))


def test_the_users_own_max_price_wins(client, me):
    _, headers = me

    explicit = _post(client, headers, q="phone", mode="existing", max_price=700).json()
    parsed = _post(client, headers, q="phone under 200 DT", mode="existing").json()

    assert explicit["filters"]["max_price_source"] == "user"
    assert Decimal(explicit["filters"]["max_price_used"]) == 700
    assert parsed["filters"]["max_price_source"] == "user"
    assert Decimal(parsed["filters"]["max_price_used"]) == 200


def test_no_budget_means_no_cap(client, db, catalog):
    _, headers = _user(db, catalog, "m604-nobudget@example.com", budget=False)

    body = _post(client, headers, q="phone", mode="existing").json()

    assert body["filters"]["max_price_source"] == "none"
    assert body["has_budget"] is False


# ---------- POST /search: live search ----------


def test_mode_new_starts_one_bounded_job(client, db, me, catalog, live_on, monkeypatch):
    user, headers = me
    monkeypatch.setattr(settings, "search_live_max_shops", 2)
    _fresh(db, catalog)
    shops = _shop_ids(catalog, "A", "B", "C", "Closed")[:3]

    response = _post(client, headers, q="Aurora phone", mode="new", shop_ids=shops)

    body = response.json()
    assert response.status_code == 200
    live = body["live"]
    assert live["status"] == "started"
    assert live["shop_ids"] == sorted(shops)[:2]
    assert live["skipped_shop_ids"] == [sorted(shops)[2]]
    assert live_on == [live["job_id"]]
    job = db.get(ScrapeJob, live["job_id"])
    assert (job.kind, job.status, job.user_id) == (JobKind.SEARCH, JobStatus.RUNNING, user.id)
    assert job.query == "aurora phone"
    assert job.search_id == body["search_id"]
    tasks = db.scalars(select(ShopTask).where(ShopTask.job_id == job.id)).all()
    assert sorted(t.shop_id for t in tasks) == sorted(shops)[:2]
    assert {t.status for t in tasks} == {ShopTaskStatus.PENDING}
    assert body["filters"]["mode"] == "new"


def test_old_live_flag_means_mode_new(client, me, live_on):
    _, headers = me

    body = _post(client, headers, q="phone", live=True).json()

    assert body["filters"]["mode"] == "new"
    assert body["live"]["status"] == "started"


def test_mode_new_only_lists_fresh_products_ranked_by_relevance(client, db, me, catalog, live_on):
    _, headers = me
    # Only Telephone Aurora was read just now; the rest is old.
    db.execute(
        update(ProductOffer)
        .where(ProductOffer.product_id == catalog["aurora"].id)
        .values(last_checked_at=datetime.now(UTC) - timedelta(minutes=2))
    )
    db.execute(
        update(ProductOffer)
        .where(ProductOffer.product_id != catalog["aurora"].id)
        .values(last_checked_at=datetime.now(UTC) - timedelta(days=3))
    )
    db.flush()

    new = _post(client, headers, q="phone", mode="new")
    existing = _post(client, headers, q="phone", mode="existing")

    assert _names(new) == ["Telephone Aurora"]
    assert "Phone Mid" in _names(existing)
    item = new.json()["items"][0]
    assert item["verdict"] is not None  # the rule-based verdict is kept


def test_existing_mode_never_starts_a_job(client, db, me, catalog, live_on):
    _, headers = me

    body = _post(client, headers, q="phone", mode="existing").json()

    assert body["live"]["status"] == "off"
    assert live_on == []
    assert db.scalars(select(ScrapeJob)).all() == []


def test_live_reading_switched_off_falls_back_to_saved_products(client, me, live_on, monkeypatch):
    _, headers = me
    monkeypatch.setattr(settings, "scan_mode", "catalog")

    body = _post(client, headers, q="phone", mode="new").json()

    assert body["live"]["status"] == "off"
    assert live_on == []


def test_shops_without_a_reader_are_unavailable_not_an_error(client, me, catalog, monkeypatch):
    _, headers = me
    monkeypatch.setattr(settings, "scan_mode", "live")
    monkeypatch.setattr("app.routers.search.run_scan_job", lambda *_: pytest.fail("no job"))

    response = _post(client, headers, q="phone", mode="new")

    assert response.status_code == 200
    assert response.json()["live"]["status"] == "unavailable"


def test_words_shorter_than_three_letters_cannot_start_a_read(client, me, live_on):
    _, headers = me

    body = _post(client, headers, q="tv", mode="new").json()

    assert body["live"]["status"] == "unavailable"
    assert live_on == []


def test_a_job_creation_failure_never_gives_a_500(client, me, live_on, monkeypatch):
    _, headers = me

    def boom(*_a, **_k):
        raise RuntimeError("db down")

    monkeypatch.setattr(jobs_service, "create_search_scan", boom)

    response = _post(client, headers, q="phone", mode="new")

    assert response.status_code == 200
    assert response.json()["live"]["status"] == "unavailable"
    assert live_on == []


def test_a_running_search_gives_busy_with_its_job(client, me, live_on):
    _, headers = me
    first = _post(client, headers, q="phone", mode="new").json()

    second = _post(client, headers, q="laptop", mode="new").json()

    assert second["live"]["status"] == "busy"
    assert second["live"]["job_id"] == first["live"]["job_id"]
    assert len(live_on) == 1


def test_a_stale_running_search_does_not_block(client, db, me, live_on):
    _, headers = me
    first = _post(client, headers, q="phone", mode="new").json()
    db.execute(
        update(ScrapeJob)
        .where(ScrapeJob.id == first["live"]["job_id"])
        .values(created_at=datetime.now(UTC) - timedelta(hours=1))
    )
    db.flush()

    second = _post(client, headers, q="laptop", mode="new").json()

    assert second["live"]["status"] == "started"


def test_a_running_scan_does_not_block_a_search_and_a_search_does_not_block_a_scan(
    client, db, me, catalog, live_on, monkeypatch
):
    user, headers = me
    scan = ScrapeJob(user_id=user.id, status=JobStatus.RUNNING)
    db.add(scan)
    db.flush()

    started = _post(client, headers, q="phone", mode="new").json()

    assert started["live"]["status"] == "started"
    # The first scan check ignores search jobs.
    monkeypatch.setattr(jobs_service, "require_scan_ready", lambda *_: None)
    db.execute(delete(ScrapeJob).where(ScrapeJob.id == scan.id))
    db.flush()
    created = jobs_service.create_first_scrape(db, user, _shop_ids(catalog, "A"))
    assert created.status is JobStatus.RUNNING


# ---------- History, GET /search/{id}, jobs ----------


def test_filters_are_saved_and_reproduced_by_get(client, db, me, catalog, live_on):
    _, headers = me
    c = catalog["shops"]["C"].id
    posted = _post(
        client, headers, q="elsewhere", shop_ids=[c], match="exact", min_similarity=0.7,
        max_price=500, mode="existing",
    ).json()  # fmt: skip
    saved = db.get(SearchHistory, posted["search_id"])

    assert saved.filters["shop_ids"] == [c]
    assert saved.filters["match"] == "exact"
    assert saved.filters["max_price"] == "500"

    again = client.get(f"{URL}/{posted['search_id']}", headers=headers).json()

    assert [i["name"] for i in again["items"]] == ["Elsewhere phone"]
    assert again["filters"]["shop_ids"] == [c]
    assert again["filters"]["match"] == "exact"
    assert again["filters"]["min_similarity"] == 0.7
    assert Decimal(again["filters"]["max_price_used"]) == 500
    assert again["live"] is None


def test_get_returns_the_live_state_of_the_linked_job(client, db, me, live_on):
    _, headers = me
    posted = _post(client, headers, q="phone", mode="new").json()
    path = f"{URL}/{posted['search_id']}"

    running = client.get(path, headers=headers).json()["live"]
    db.execute(
        update(ScrapeJob).where(ScrapeJob.id == posted["live"]["job_id"]).values(status=JobStatus.PARTIAL)
    )
    db.flush()
    finished = client.get(path, headers=headers).json()["live"]

    assert (running["status"], running["job_status"]) == ("running", "running")
    assert (finished["status"], finished["job_status"]) == ("finished", "partial")
    assert len(live_on) == 1  # GET never starts a scan


def test_get_of_a_new_search_stays_frozen_to_its_saved_results(client, db, me, catalog, live_on):
    _, headers = me
    _fresh(db, catalog)
    posted = _post(client, headers, q="phone", mode="new").json()
    first = _names(client.get(f"{URL}/{posted['search_id']}", headers=headers))
    db.execute(update(ProductOffer).values(last_checked_at=datetime.now(UTC) - timedelta(days=9)))
    db.flush()

    later = _names(client.get(f"{URL}/{posted['search_id']}", headers=headers))

    assert first and later == first


def test_search_jobs_are_hidden_from_the_list_but_readable_by_their_owner(
    client, db, me, catalog, live_on
):
    _, headers = me
    _, other = _user(db, catalog, "m604-other@example.com")
    job_id = _post(client, headers, q="phone", mode="new").json()["live"]["job_id"]

    listed = client.get(JOBS, headers=headers).json()
    mine = client.get(f"{JOBS}/{job_id}", headers=headers)
    theirs = client.get(f"{JOBS}/{job_id}", headers=other)

    assert listed == []
    assert mine.status_code == 200
    assert mine.json()["kind"] == "search" and mine.json()["query"] == "phone"
    assert theirs.status_code == 404


# ---------- Runner (real commits, fake adapters) ----------

PREFIX = "zzlive"


@pytest.fixture
def committed():
    with SessionLocal() as db:
        if db.scalar(select(Category).where(Category.name == "Phones")) is None:
            db.add(Category(name="Phones"))
        shops = [
            Shop(name=f"Live {n}", slug=f"{PREFIX}-{n}", base_url=f"https://{PREFIX}{n}.test",
                 domain=f"{PREFIX}{n}.test")
            for n in ("a", "b")
        ]  # fmt: skip
        user = User(email=f"{PREFIX}@example.com", password_hash="x")
        db.add_all([*shops, user])
        db.flush()
        search = SearchHistory(
            user_id=user.id, query="aurora phone", label="aurora phone",
            filters={"shop_ids": [s.id for s in shops], "mode": "new", "match": "similar",
                     "min_similarity": 0.5, "max_price": None, "max_price_used": None,
                     "max_price_source": "none"},
        )  # fmt: skip
        db.add(search)
        db.flush()
        job = ScrapeJob(
            user_id=user.id, kind=JobKind.SEARCH, query="aurora phone", search_id=search.id,
            status=JobStatus.RUNNING,
        )  # fmt: skip
        db.add(job)
        db.flush()
        db.add_all([ShopTask(job_id=job.id, shop_id=s.id) for s in shops])
        db.commit()
        ids = {"job": job.id, "user": user.id, "search": search.id, "shops": [s.id for s in shops]}
    yield ids
    with SessionLocal() as db:
        db.execute(delete(SearchResult).where(SearchResult.search_id == ids["search"]))
        db.execute(delete(ProductOffer).where(ProductOffer.shop_id.in_(ids["shops"])))
        db.execute(delete(Product).where(Product.catalog_key.startswith(PREFIX)))
        db.execute(delete(ShopTask).where(ShopTask.job_id == ids["job"]))
        db.execute(delete(ScrapeJob).where(ScrapeJob.id == ids["job"]))
        db.execute(delete(SearchHistory).where(SearchHistory.id == ids["search"]))
        db.execute(delete(User).where(User.id == ids["user"]))
        db.execute(delete(Shop).where(Shop.id.in_(ids["shops"])))
        db.commit()


class FakeAdapter:
    def __init__(self, slug, fail=False):
        self.slug, self.fail = slug, fail

    def __enter__(self):
        if self.fail:
            raise RuntimeError("shop is down")
        return self

    def __exit__(self, *_):
        return False

    def products(self):
        return [CatalogProduct(f"{PREFIX}-aurora", "Phone Aurora Live", "Zorbo", None, "Phones", {},
                               "https://img.test/a.jpg")]  # fmt: skip

    def offers(self):
        return [CatalogOffer(f"{PREFIX}-aurora", self.slug, f"{self.slug}-1", Decimal("150"),
                             f"https://{self.slug}.test/a", "in_stock")]  # fmt: skip


def test_a_search_job_reads_with_the_query_words_and_refreshes_the_search(monkeypatch, committed):
    monkeypatch.setattr(settings, "scan_mode", "live")
    monkeypatch.setattr(settings, "search_live_max_products", 7)
    monkeypatch.setattr(settings, "search_live_shop_seconds", 12.0)
    seen: list[ScanOptions] = []

    def factory(slug, options):
        seen.append(options)
        return FakeAdapter(slug)

    run_scan_job(committed["job"], adapter_factory=factory, embedder_factory=lambda: None,
                 qdrant_factory=lambda: None, index_in_background=False)  # fmt: skip

    assert len(seen) == 2
    for options in seen:
        assert options.prefer_keywords == ("aurora", "phone")
        assert options.max_products == 7
        assert options.time_budget == 12.0
    with SessionLocal() as db:
        assert db.get(ScrapeJob, committed["job"]).status == JobStatus.COMPLETED
        product = db.scalar(select(Product).where(Product.catalog_key == f"{PREFIX}-aurora"))
        stored = db.scalars(select(SearchResult).where(SearchResult.search_id == committed["search"])).all()
        assert [r.product_id for r in stored] == [product.id]


def test_one_shop_failing_gives_a_partial_job_with_its_message(monkeypatch, committed):
    monkeypatch.setattr(settings, "scan_mode", "live")

    run_scan_job(
        committed["job"],
        adapter_factory=lambda slug, _o: FakeAdapter(slug, fail=slug.endswith("-a")),
        embedder_factory=lambda: None,
        qdrant_factory=lambda: None,
        index_in_background=False,
    )

    with SessionLocal() as db:
        job = db.get(ScrapeJob, committed["job"])
        tasks = {t.shop.slug: t for t in db.scalars(select(ShopTask).where(ShopTask.job_id == job.id))}
        assert job.status == JobStatus.PARTIAL
        assert tasks[f"{PREFIX}-a"].status == ShopTaskStatus.FAILED
        assert "shop is down" in tasks[f"{PREFIX}-a"].error_message
        assert tasks[f"{PREFIX}-b"].status == ShopTaskStatus.COMPLETED
        assert db.scalar(select(Product).where(Product.catalog_key == f"{PREFIX}-aurora")) is not None


def test_a_broken_refresh_never_fails_the_job(monkeypatch, committed):
    monkeypatch.setattr(settings, "scan_mode", "live")
    monkeypatch.setattr(search_service, "run_search", lambda *a, **k: 1 / 0)

    run_scan_job(committed["job"], adapter_factory=lambda slug, _o: FakeAdapter(slug),
                 embedder_factory=lambda: None, qdrant_factory=lambda: None,
                 index_in_background=False)  # fmt: skip

    with SessionLocal() as db:
        assert db.get(ScrapeJob, committed["job"]).status == JobStatus.COMPLETED
