"""Editing setup starts a new scan when what the scan reads changes.

Categories, shops and wanted products drive the scan; the budget does not
(verdicts are recomputed per request). The first scan is never started here:
the scan screen starts it after setup. The scan itself is not run (the runner
is replaced by a recorder).
"""

from decimal import Decimal

import pytest
from sqlalchemy import insert, select

from app.core.security import create_access_token
from app.models.catalog import Shop
from app.models.enums import UserStatus
from app.models.jobs import JobStatus, ScrapeJob, ShopTask
from app.models.profile import Category, WantedProduct, user_categories, user_shops
from app.models.user import User
from app.services import scan_runner


@pytest.fixture
def started(monkeypatch) -> list[int]:
    """The job ids handed to the scan runner (the scan does not run)."""
    calls: list[int] = []
    monkeypatch.setattr(scan_runner, "run_scan_job", lambda job_id, **_: calls.append(job_id))
    return calls


@pytest.fixture
def setup(db):
    laptops = Category(name="Rescan Laptops")
    phones = Category(name="Rescan Phones")
    shops = [
        Shop(name=f"Rescan {n}", slug=f"rescan-{n}", base_url=f"https://rescan-{n}.test", domain=f"rescan-{n}.test")
        for n in ("a", "b")
    ]
    db.add_all([laptops, phones, *shops])
    db.flush()
    user = User(
        email="rescan@example.com",
        password_hash="x",
        full_name="Rescan User",
        city="Tunis",
        status=UserStatus.STUDENT,
    )
    db.add(user)
    db.flush()
    db.execute(insert(user_categories).values(user_id=user.id, category_id=laptops.id))
    db.execute(insert(user_shops).values(user_id=user.id, shop_id=shops[0].id))
    db.add(WantedProduct(user_id=user.id, label="Gaming laptop", category_id=laptops.id))
    db.flush()
    return {
        "user": user,
        "headers": {"Authorization": f"Bearer {create_access_token(user.id)}"},
        "laptops": laptops,
        "phones": phones,
        "shops": shops,
    }


def _finished_scan(db, user, status=JobStatus.COMPLETED) -> ScrapeJob:
    job = ScrapeJob(user_id=user.id, status=status)
    db.add(job)
    db.flush()
    return job


def _jobs(db, user) -> list[ScrapeJob]:
    db.expire_all()
    return list(db.scalars(select(ScrapeJob).where(ScrapeJob.user_id == user.id).order_by(ScrapeJob.id)))


def _prefs(category_ids, labels=("Gaming laptop",)):
    return {
        "categories": category_ids,
        "wanted_products": [{"label": label, "category_id": None} for label in labels],
    }


def test_changing_shops_after_a_scan_starts_a_new_scan(client, db, setup, started):
    _finished_scan(db, setup["user"])
    shop_ids = [s.id for s in setup["shops"]]

    response = client.put("/api/v1/me/shops", headers=setup["headers"], json={"shop_ids": shop_ids})

    assert response.status_code == 200
    rescan = response.json()["rescan"]
    assert rescan["status"] == "started"
    new_job = _jobs(db, setup["user"])[-1]
    assert rescan["job_id"] == new_job.id
    assert started == [new_job.id]
    tasks = db.scalars(select(ShopTask).where(ShopTask.job_id == new_job.id)).all()
    assert sorted(t.shop_id for t in tasks) == sorted(shop_ids)


def test_saving_the_same_shops_starts_nothing(client, db, setup, started):
    _finished_scan(db, setup["user"])

    response = client.put(
        "/api/v1/me/shops", headers=setup["headers"], json={"shop_ids": [setup["shops"][0].id]}
    )

    assert response.json()["rescan"] == {"status": "not_needed", "job_id": None}
    assert started == []
    assert len(_jobs(db, setup["user"])) == 1


def test_changing_categories_starts_a_new_scan(client, db, setup, started):
    _finished_scan(db, setup["user"])
    body = _prefs([setup["laptops"].id, setup["phones"].id])

    response = client.put("/api/v1/preferences", headers=setup["headers"], json=body)

    assert response.status_code == 200
    assert response.json()["rescan"]["status"] == "started"
    assert len(started) == 1


@pytest.mark.parametrize(
    ("labels", "status"),
    [
        (("Gaming laptop",), "not_needed"),
        (("  gaming   LAPTOP ",), "not_needed"),  # same wanted product, other spelling
        (("Gaming laptop", "Phone under 800 DT"), "started"),
        ((), "started"),
    ],
)
def test_wanted_products_drive_the_rescan(client, db, setup, started, labels, status):
    _finished_scan(db, setup["user"])

    response = client.put(
        "/api/v1/preferences", headers=setup["headers"], json=_prefs([setup["laptops"].id], labels)
    )

    assert response.json()["rescan"]["status"] == status


def test_no_rescan_before_the_first_scan(client, db, setup, started):
    response = client.put(
        "/api/v1/me/shops", headers=setup["headers"], json={"shop_ids": [s.id for s in setup["shops"]]}
    )

    assert response.json()["rescan"]["status"] == "not_needed"
    assert started == []
    assert _jobs(db, setup["user"]) == []


def test_a_running_scan_is_not_doubled(client, db, setup, started):
    _finished_scan(db, setup["user"], status=JobStatus.RUNNING)

    response = client.put(
        "/api/v1/me/shops", headers=setup["headers"], json={"shop_ids": [s.id for s in setup["shops"]]}
    )

    assert response.json()["rescan"]["status"] == "already_running"
    assert started == []
    assert len(_jobs(db, setup["user"])) == 1


def test_the_shopping_screen_starts_a_new_scan(client, db, setup, started):
    _finished_scan(db, setup["user"])

    response = client.put(
        "/api/v1/me/shopping",
        headers=setup["headers"],
        json={
            "categories": [setup["phones"].id],
            "wanted_products": [],
            "shop_ids": [setup["shops"][1].id],
        },
    )

    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["rescan"]["status"] == "started"
    assert len(started) == 1


def test_a_budget_change_starts_no_scan(client, db, setup, started):
    _finished_scan(db, setup["user"])

    response = client.put(
        "/api/v1/budget",
        headers=setup["headers"],
        json={
            "starting_balance": "900",
            "payday_amount": "800",
            "payday_day": 27,
            "savings": "0",
            "monthly_purchase_limit": None,
            "max_instalment": "0",
        },
    )

    assert response.status_code in (200, 204), response.text
    assert started == []
    assert len(_jobs(db, setup["user"])) == 1
    assert Decimal("900") == Decimal(str(setup["user"].budget.starting_balance))
