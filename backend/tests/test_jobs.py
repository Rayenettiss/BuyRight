import pytest
from sqlalchemy import insert, select

from app.core.security import hash_password
from app.models.catalog import Shop
from app.models.enums import UserStatus
from app.models.profile import Category, user_categories, user_shops
from app.models.user import User
from app.services import jobs as jobs_service


@pytest.fixture
def test_user(db):
    # A finished profile: the first scan needs it (plus a category and shops,
    # added by the test_shops fixture).
    user = User(
        email="ada.lovelace@example.com",
        password_hash=hash_password("correct-horse"),
        full_name="Ada Lovelace",
        city="Tunis",
        status=UserStatus.STUDENT,
    )
    db.add(user)
    db.flush()
    return user


@pytest.fixture
def other_user(db):
    user = User(
        email="other.user@example.com",
        password_hash=hash_password("correct-horse"),
    )
    db.add(user)
    db.flush()
    return user


@pytest.fixture
def auth_headers(client, test_user):
    res = client.post(
        "/api/v1/auth/login",
        json={"email": test_user.email, "password": "correct-horse"},
    )
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def other_auth_headers(client, other_user):
    res = client.post(
        "/api/v1/auth/login",
        json={"email": other_user.email, "password": "correct-horse"},
    )
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _select_for(db, user, shops):
    """The shopping screen of the setup: one category and the given shops."""
    category = db.scalar(select(Category).where(Category.name == "Jobs Test Category"))
    if category is None:
        category = Category(name="Jobs Test Category")
        db.add(category)
        db.flush()
    db.execute(insert(user_categories).values(user_id=user.id, category_id=category.id))
    db.execute(
        insert(user_shops),
        [{"user_id": user.id, "shop_id": shop.id} for shop in shops],
    )
    db.flush()


@pytest.fixture
def test_shops(db, test_user):
    existing = list(db.scalars(select(Shop).where(Shop.is_active.is_(True))).all())
    if len(existing) >= 3:
        picked = existing[:3]
        _select_for(db, test_user, picked)
        return picked
    shops = [
        Shop(
            name="Shop One",
            slug="shop-one",
            base_url="https://one.test",
            domain="one.test",
            is_active=True,
        ),
        Shop(
            name="Shop Two",
            slug="shop-two",
            base_url="https://two.test",
            domain="two.test",
            is_active=True,
        ),
        Shop(
            name="Shop Three",
            slug="shop-three",
            base_url="https://three.test",
            domain="three.test",
            is_active=True,
        ),
    ]
    db.add_all(shops)
    db.flush()
    picked = list(db.scalars(select(Shop).where(Shop.is_active.is_(True))).all())[:3]
    _select_for(db, test_user, picked)
    return picked


def test_first_scrape_starts_job_with_task_per_shop(
    client, db, auth_headers, test_shops, monkeypatch
):
    # Prevent background runner from mutating state; this test checks job/task creation.
    import app.routers.jobs as jobs_router
    monkeypatch.setattr(jobs_router, "run_scan_job", lambda *a, **k: None)
    # Test POST /jobs/first-scrape: one task per shop the user picked (test_shops),
    # not per active shop in the catalog.
    picked = test_shops
    res = client.post("/api/v1/jobs/first-scrape", headers=auth_headers)
    assert res.status_code == 201
    data = res.json()
    job_id = data["id"]
    assert data["status"] == "running"
    assert data["shop_count"] == len(picked)

    # Test GET /jobs/{id}
    res_get = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers)
    assert res_get.status_code == 200
    job_data = res_get.json()
    assert job_data["id"] == job_id
    assert job_data["status"] == "running"
    assert job_data["progress_pct"] == 0
    assert sorted(t["shop_id"] for t in job_data["shop_tasks"]) == sorted(s.id for s in picked)
    assert all(t["status"] == "pending" for t in job_data["shop_tasks"])


def test_first_scrape_api_v1_prefix_also_works(client, auth_headers, test_shops):
    # Test POST /api/v1/jobs/first-scrape
    res = client.post("/api/v1/jobs/first-scrape", headers=auth_headers)
    assert res.status_code == 201
    job_id = res.json()["id"]

    # Test GET /api/v1/jobs/{id}
    res_get = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers)
    assert res_get.status_code == 200
    assert res_get.json()["id"] == job_id


def test_first_scrape_with_selected_shops(client, auth_headers, test_shops):
    selected_ids = [test_shops[0].id, test_shops[2].id]
    res = client.post(
        "/api/v1/jobs/first-scrape",
        json={"shop_ids": selected_ids},
        headers=auth_headers,
    )
    assert res.status_code == 201
    data = res.json()
    assert data["shop_count"] == 2

    job = client.get(f"/api/v1/jobs/{data['id']}", headers=auth_headers).json()
    task_shop_ids = [t["shop_id"] for t in job["shop_tasks"]]
    assert sorted(task_shop_ids) == sorted(selected_ids)


def test_first_scrape_with_invalid_shop_ids(client, auth_headers, test_shops):
    res = client.post(
        "/api/v1/jobs/first-scrape",
        json={"shop_ids": [99999]},
        headers=auth_headers,
    )
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "INVALID_SHOP_IDS"


def test_duplicate_running_job_rejected(client, auth_headers, test_shops, monkeypatch):
    import app.routers.jobs as jobs_router
    monkeypatch.setattr(jobs_router, "run_scan_job", lambda *a, **k: None)
    res1 = client.post("/api/v1/jobs/first-scrape", headers=auth_headers)
    assert res1.status_code == 201

    res2 = client.post("/api/v1/jobs/first-scrape", headers=auth_headers)
    assert res2.status_code == 409
    assert res2.json()["error"]["code"] == "JOB_ALREADY_RUNNING"


def test_failing_shop_does_not_stop_others_and_reports_partial(
    client, db, auth_headers, test_shops, monkeypatch
):
    import app.routers.jobs as jobs_router
    monkeypatch.setattr(jobs_router, "run_scan_job", lambda *a, **k: None)
    # Pass exactly 3 selected shops
    selected_ids = [s.id for s in test_shops[:3]]
    res = client.post(
        "/api/v1/jobs/first-scrape",
        json={"shop_ids": selected_ids},
        headers=auth_headers,
    )
    job_id = res.json()["id"]

    job_data = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers).json()
    task1_id = job_data["shop_tasks"][0]["id"]
    task2_id = job_data["shop_tasks"][1]["id"]
    task3_id = job_data["shop_tasks"][2]["id"]

    # Shop 1 starts and completes successfully with 214 products
    jobs_service.start_shop_task(db, task1_id)
    jobs_service.complete_shop_task(db, task1_id, products_found=214)

    # Check intermediate progress: 1 of 3 completed -> 33%
    mid_job = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers).json()
    assert mid_job["progress_pct"] == 33
    assert mid_job["status"] == "running"

    # Shop 2 fails with network timeout error
    jobs_service.start_shop_task(db, task2_id)
    jobs_service.fail_shop_task(
        db, task2_id, error_message="Scraper connection timed out"
    )

    # Shop 2 failure does NOT stop Shop 3: Shop 3 completes with 96 products
    jobs_service.start_shop_task(db, task3_id)
    jobs_service.complete_shop_task(db, task3_id, products_found=96)

    # Now all tasks are done (2 completed, 1 failed) -> Overall job is reported as "partial"
    final_job = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers).json()
    assert final_job["status"] == "partial"
    assert final_job["progress_pct"] == 100
    assert final_job["total_products"] == 310  # 214 + 96
    assert final_job["finished_at"] is not None

    tasks_by_id = {t["id"]: t for t in final_job["shop_tasks"]}
    assert tasks_by_id[task1_id]["status"] == "completed"
    assert tasks_by_id[task1_id]["products_found"] == 214

    assert tasks_by_id[task2_id]["status"] == "failed"
    assert tasks_by_id[task2_id]["error_message"] == "Scraper connection timed out"

    assert tasks_by_id[task3_id]["status"] == "completed"
    assert tasks_by_id[task3_id]["products_found"] == 96


def test_all_shops_completed_sets_completed_status(
    client, db, auth_headers, test_shops
):
    selected_ids = [s.id for s in test_shops[:3]]
    res = client.post(
        "/api/v1/jobs/first-scrape",
        json={"shop_ids": selected_ids},
        headers=auth_headers,
    )
    job_id = res.json()["id"]

    job_data = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers).json()
    for task in job_data["shop_tasks"]:
        jobs_service.complete_shop_task(db, task["id"], products_found=50)

    final_job = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers).json()
    assert final_job["status"] == "completed"
    assert final_job["total_products"] == 150
    assert final_job["progress_pct"] == 100


def test_all_shops_failed_sets_failed_status(client, db, auth_headers, test_shops):
    selected_ids = [s.id for s in test_shops[:3]]
    res = client.post(
        "/api/v1/jobs/first-scrape",
        json={"shop_ids": selected_ids},
        headers=auth_headers,
    )
    job_id = res.json()["id"]

    job_data = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers).json()
    for task in job_data["shop_tasks"]:
        jobs_service.fail_shop_task(db, task["id"], error_message="Service unavailable")

    final_job = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers).json()
    assert final_job["status"] == "failed"
    assert final_job["total_products"] == 0
    assert final_job["progress_pct"] == 100


def test_user_cannot_access_other_users_job(
    client, auth_headers, other_auth_headers, test_shops
):
    res = client.post("/api/v1/jobs/first-scrape", headers=auth_headers)
    job_id = res.json()["id"]

    res_other = client.get(f"/api/v1/jobs/{job_id}", headers=other_auth_headers)
    assert res_other.status_code == 404
    assert res_other.json()["error"]["code"] == "JOB_NOT_FOUND"


def test_list_jobs_returns_user_jobs(client, db, auth_headers, test_shops):
    res = client.post("/api/v1/jobs/first-scrape", headers=auth_headers)
    job_id = res.json()["id"]

    list_res = client.get("/api/v1/jobs", headers=auth_headers)
    assert list_res.status_code == 200
    jobs = list_res.json()
    assert len(jobs) == 1
    assert jobs[0]["id"] == job_id

def test_jobs_routes_are_not_duplicated_and_only_under_api_v1():
    from app.main import app

    schema = app.openapi()
    paths = schema["paths"]
    job_paths = {
        p: sorted(m.upper() for m in ops.keys() if m not in {"parameters"})
        for p, ops in paths.items()
        if "jobs" in p
    }
    # No unprefixed /jobs duplicate mount.
    assert not any(path == "/jobs" or path.startswith("/jobs/") for path in job_paths)
    # Expected API v1 routes exist.
    assert job_paths.get("/api/v1/jobs/first-scrape") == ["POST"]
    assert job_paths.get("/api/v1/jobs/{job_id}") == ["GET"]
    assert job_paths.get("/api/v1/jobs") == ["GET"]
    assert job_paths.get("/api/v1/jobs/{job_id}/simulate") == ["POST"]
    # No duplicate operations are possible in OpenAPI schema; also ensure no /api/v1/api/v1 accidents.
    assert not any("/api/v1/api/v1/" in p for p in job_paths)

    # WS route is not exposed in OpenAPI; verify the real mounted path and uniqueness.
    assert app.url_path_for("job_events", job_id=1) == "/api/v1/jobs/1/ws"

    # The route is declared once in the jobs router.
    from app.routers.jobs import router as jobs_router

    ws_local = [r for r in jobs_router.routes if getattr(r, "name", "") == "job_events"]
    assert len(ws_local) == 1
    # Router-local path includes the router prefix; mounted path is verified via url_path_for above.
    assert getattr(ws_local[0], "path", "") == "/jobs/{job_id}/ws"



def test_simulate_endpoint_uses_live_runner_not_legacy(client, auth_headers, test_shops, monkeypatch):
    called = {}

    def fake_run(job_id, **kwargs):
        called.setdefault("ids", []).append(job_id)

    import app.routers.jobs as jobs_router

    monkeypatch.setattr(jobs_router, "run_scan_job", fake_run)

    res = client.post("/api/v1/jobs/first-scrape", headers=auth_headers, json={"simulate": True})
    assert res.status_code == 201
    job_id = res.json()["id"]

    res2 = client.post(f"/api/v1/jobs/{job_id}/simulate", headers=auth_headers)
    assert res2.status_code == 200
    assert res2.json()["id"] == job_id
    # BackgroundTasks run after responses in TestClient; both calls should use live runner.
    assert called["ids"] == [job_id, job_id]


def test_simulate_endpoint_returns_404_for_other_user(client, auth_headers, other_auth_headers, test_shops):
    res = client.post("/api/v1/jobs/first-scrape", headers=auth_headers)
    job_id = res.json()["id"]
    res_other = client.post(f"/api/v1/jobs/{job_id}/simulate", headers=other_auth_headers)
    assert res_other.status_code == 404
    assert res_other.json()["error"]["code"] == "JOB_NOT_FOUND"
