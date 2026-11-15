import pytest

from app.core import rate_limit as rate_limit_module
from app.core.config import settings
from app.core.rate_limit import SlidingWindowLimiter, limiter

pytestmark = pytest.mark.usefixtures("rate_limit_on", "google_configured")


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch) -> Clock:
    fake = Clock()
    monkeypatch.setattr(limiter, "clock", fake)
    return fake


def _assert_limited(response, retry_after=None):
    assert response.status_code == 429, response.text
    assert response.json()["error"] == {
        "code": "RATE_LIMITED",
        "message": "Too many requests. Please try again later.",
    }
    assert int(response.headers["retry-after"]) >= 1
    if retry_after is not None:
        assert response.headers["retry-after"] == str(retry_after)


# (name, method, path, request kwargs builder (i -> kwargs), allowed per window)
# Bodies are invalid or failing on purpose: the limiter counts every call.
ENDPOINTS = [
    ("register", "post", "/api/v1/auth/register",
     lambda i: {"json": {"email": f"u{i}@example.com", "password": "short"}}, 5),
    ("login", "post", "/api/v1/auth/login",
     lambda i: {"json": {"email": f"u{i}@example.com", "password": "nope"}}, 10),
    ("refresh", "post", "/api/v1/auth/refresh",
     lambda i: {"json": {"refresh_token": "garbage"}}, 30),
    ("forgot-password", "post", "/api/v1/auth/forgot-password",
     lambda i: {"json": {"email": f"u{i}@example.com"}}, 5),
    ("reset-password", "post", "/api/v1/auth/reset-password",
     lambda i: {"json": {"token": "garbage", "password": "long-enough-1"}}, 10),
    ("oauth-start", "get", "/api/v1/auth/oauth/google",
     lambda i: {"follow_redirects": False}, 20),
    ("oauth-callback", "get", "/api/v1/auth/oauth/google/callback",
     lambda i: {"params": {"error": "x"}, "follow_redirects": False}, 20),
]


@pytest.mark.parametrize(
    ("method", "path", "kwargs", "allowed"),
    [e[1:] for e in ENDPOINTS],
    ids=[e[0] for e in ENDPOINTS],
)
def test_endpoint_answers_429_after_its_limit(client, clock, method, path, kwargs, allowed):
    send = getattr(client, method)
    for i in range(allowed):
        assert send(path, **kwargs(i)).status_code != 429, f"call {i + 1}"

    response = send(path, **kwargs(allowed))

    _assert_limited(response)


def test_login_is_also_limited_per_ip_and_email(client, clock):
    body = {"email": "ada@example.com", "password": "wrong-password"}
    for _ in range(5):
        assert client.post("/api/v1/auth/login", json=body).status_code == 401

    _assert_limited(client.post("/api/v1/auth/login", json=body))
    # Another email from the same IP is still allowed
    other = {"email": "bob@example.com", "password": "wrong-password"}
    assert client.post("/api/v1/auth/login", json=other).status_code == 401


def test_login_email_is_matched_case_insensitively(client, clock):
    for i in range(5):
        email = "ada@example.com" if i % 2 else "ADA@Example.com"
        client.post("/api/v1/auth/login", json={"email": email, "password": "x"})
    _assert_limited(
        client.post("/api/v1/auth/login", json={"email": "Ada@EXAMPLE.com", "password": "x"})
    )


def test_retry_after_counts_down_and_window_expiry_frees_the_endpoint(client, clock):
    body = {"email": "ada@example.com", "password": "short"}
    for _ in range(5):
        client.post("/api/v1/auth/register", json=body)
    clock.now += 10

    _assert_limited(client.post("/api/v1/auth/register", json=body), retry_after=50)

    clock.now += 49
    _assert_limited(client.post("/api/v1/auth/register", json=body), retry_after=1)
    clock.now += 1
    assert client.post("/api/v1/auth/register", json=body).status_code == 422


def test_rejected_calls_do_not_extend_the_lockout(client, clock):
    body = {"email": "ada@example.com", "password": "short"}
    for _ in range(5):
        client.post("/api/v1/auth/register", json=body)
    for _ in range(20):
        _assert_limited(client.post("/api/v1/auth/register", json=body))
    clock.now += 60
    assert client.post("/api/v1/auth/register", json=body).status_code == 422


def test_limits_are_separate_per_endpoint(client, clock):
    for _ in range(5):
        client.post("/api/v1/auth/register", json={"email": "a@b.co", "password": "x"})
    _assert_limited(
        client.post("/api/v1/auth/register", json={"email": "a@b.co", "password": "x"})
    )
    assert (
        client.post("/api/v1/auth/refresh", json={"refresh_token": "x"}).status_code
        == 401
    )


def test_forgot_password_ip_limit_is_15_minutes(client, clock, sent_emails):
    for i in range(5):
        assert client.post(
            "/api/v1/auth/forgot-password", json={"email": f"u{i}@example.com"}
        ).status_code == 202
    clock.now += 14 * 60
    _assert_limited(
        client.post("/api/v1/auth/forgot-password", json={"email": "z@example.com"})
    )
    clock.now += 60
    assert client.post(
        "/api/v1/auth/forgot-password", json={"email": "z@example.com"}
    ).status_code == 202


def test_disabled_limiter_never_blocks(client, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_enabled", False)
    for _ in range(30):
        assert (
            client.post(
                "/api/v1/auth/register", json={"email": "a@b.co", "password": "x"}
            ).status_code
            == 422
        )
    assert len(limiter) == 0


# --- client IP ----------------------------------------------------------------


def _register_from(client, forwarded):
    return client.post(
        "/api/v1/auth/register",
        json={"email": "a@b.co", "password": "x"},
        headers={"X-Forwarded-For": forwarded},
    )


def test_x_forwarded_for_is_ignored_unless_trusted(client, clock):
    for i in range(5):
        _register_from(client, f"10.0.0.{i}")  # spoofing different IPs
    _assert_limited(_register_from(client, "10.0.0.99"))


def test_x_forwarded_for_first_entry_is_used_when_trusted(client, clock, monkeypatch):
    monkeypatch.setattr(settings, "trust_proxy_headers", True)
    for _ in range(5):
        assert _register_from(client, "1.1.1.1, 10.0.0.1").status_code == 422
    _assert_limited(_register_from(client, "1.1.1.1, 10.0.0.2"))  # same client IP
    assert _register_from(client, "2.2.2.2, 10.0.0.1").status_code == 422


def test_trusted_proxy_without_the_header_falls_back_to_the_socket_ip(
    client, clock, monkeypatch
):
    monkeypatch.setattr(settings, "trust_proxy_headers", True)
    for _ in range(5):
        client.post("/api/v1/auth/register", json={"email": "a@b.co", "password": "x"})
    _assert_limited(
        client.post("/api/v1/auth/register", json={"email": "a@b.co", "password": "x"})
    )


# --- the limiter itself -----------------------------------------------------------


def test_sliding_window_unit():
    now = [0.0]
    unit = SlidingWindowLimiter(clock=lambda: now[0])
    assert unit.hit("k", 2, 10) is None
    now[0] = 4
    assert unit.hit("k", 2, 10) is None
    assert unit.hit("k", 2, 10) == 6  # first hit leaves the window at t=10
    assert unit.hit("other", 2, 10) is None
    now[0] = 10  # the first hit just expired: exactly one slot is free
    assert unit.hit("k", 2, 10) is None
    assert unit.hit("k", 2, 10) == 4


def test_stale_keys_are_purged_so_memory_cannot_grow_forever(monkeypatch):
    monkeypatch.setattr(rate_limit_module, "_PURGE_EVERY", 10)
    now = [0.0]
    unit = SlidingWindowLimiter(clock=lambda: now[0])
    for i in range(9):
        unit.hit(f"ip-{i}", 5, 60)
    assert len(unit) == 9

    now[0] = 1000.0  # every window is long over
    unit.hit("fresh", 5, 60)  # the 10th call triggers the sweep

    assert len(unit) == 1
