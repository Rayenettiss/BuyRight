from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.security import (
    ALGORITHM,
    create_access_token,
    create_oauth_state,
    decode_token,
    hash_password,
)
from app.main import app
from app.models.user import User
from app.services.oauth import (
    GoogleClient,
    GoogleError,
    GoogleProfile,
    get_google_client,
)

START = "/api/v1/auth/oauth/google"
CALLBACK = "/api/v1/auth/oauth/google/callback"
FRONTEND_FAILURE = "http://frontend.test/login?error=google_failed"

pytestmark = pytest.mark.usefixtures("google_configured")


class FakeGoogle:
    """Stands in for GoogleClient: no network."""

    def __init__(self, profile=None, fail_exchange=False, fail_profile=False):
        self.profile = profile or GoogleProfile(
            sub="g-123", email="Ada@Example.com", email_verified=True, name="Ada L."
        )
        self.fail_exchange = fail_exchange
        self.fail_profile = fail_profile
        self.codes: list[str] = []

    def exchange_code(self, code: str) -> str:
        self.codes.append(code)
        if self.fail_exchange:
            raise GoogleError("token endpoint answered 400")
        return "google-access-token"

    def fetch_profile(self, access_token: str) -> GoogleProfile:
        assert access_token == "google-access-token"
        if self.fail_profile:
            raise GoogleError("userinfo endpoint answered 401")
        return self.profile


@pytest.fixture
def google():
    fake = FakeGoogle()
    app.dependency_overrides[get_google_client] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_google_client, None)


def _start(client):
    """Run the start step: returns (state, nonce) and keeps the cookie in the jar."""
    response = client.get(START, follow_redirects=False)
    assert response.status_code == 302
    query = parse_qs(urlsplit(response.headers["location"]).query)
    return query["state"][0], client.cookies.get("oauth_nonce")


def _callback(client, **params):
    return client.get(CALLBACK, params=params, follow_redirects=False)


def _assert_failure(response):
    assert response.status_code == 303
    assert response.headers["location"] == FRONTEND_FAILURE
    # Nothing about the cause reaches the browser
    assert "access_token" not in response.headers["location"]


def _fragment(response) -> dict[str, str]:
    location = urlsplit(response.headers["location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == (
        "http://frontend.test/auth/callback"
    )
    assert location.query == ""  # tokens are never in the query string
    return {k: v[0] for k, v in parse_qs(location.fragment).items()}


# --- start ------------------------------------------------------------------


def test_start_redirects_to_google_and_sets_nonce_cookie(client):
    response = client.get(START, follow_redirects=False)

    assert response.status_code == 302
    location = urlsplit(response.headers["location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == (
        "https://accounts.google.com/o/oauth2/v2/auth"
    )
    query = {k: v[0] for k, v in parse_qs(location.query).items()}
    assert query["client_id"] == "test-client-id"
    assert query["redirect_uri"] == settings.google_redirect_uri
    assert query["response_type"] == "code"
    assert query["scope"] == "openid email profile"
    assert query["prompt"] == "select_account"

    state = jwt.decode(query["state"], settings.jwt_secret, algorithms=[ALGORITHM])
    assert state["type"] == "oauth_state"
    assert state["nonce"] == client.cookies.get("oauth_nonce")
    assert state["exp"] - state["iat"] == 600

    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "path=/api/v1/auth/oauth" in cookie
    assert "max-age=600" in cookie
    assert "secure" not in cookie.replace("samesite", "")  # development


def test_start_cookie_is_secure_outside_development(client, monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    response = client.get(START, follow_redirects=False)
    assert "secure" in response.headers["set-cookie"].lower()


def test_start_uses_a_new_nonce_each_time(client):
    first = _start(client)
    second = _start(client)
    assert first[1] != second[1]


@pytest.mark.parametrize("missing", ["google_client_id", "google_client_secret"])
def test_start_is_503_when_not_configured(client, monkeypatch, missing):
    monkeypatch.setattr(settings, missing, "")
    response = client.get(START, follow_redirects=False)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "OAUTH_NOT_CONFIGURED"
    assert "set-cookie" not in response.headers


# --- callback: success --------------------------------------------------------


def test_callback_creates_a_user_and_redirects_with_tokens_in_fragment(
    client, db, google
):
    state, _ = _start(client)

    response = _callback(client, code="the-code", state=state)

    assert response.status_code == 303
    fragment = _fragment(response)
    assert fragment["token_type"] == "bearer"
    user = db.scalar(select(User).where(User.email == "ada@example.com"))
    assert user is not None
    assert user.google_id == "g-123"
    assert user.full_name == "Ada L."
    assert user.password_hash is None
    assert decode_token(fragment["access_token"], "access") == user.id
    assert decode_token(fragment["refresh_token"], "refresh") == user.id
    assert google.codes == ["the-code"]

    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert 'oauth_nonce=""' in response.headers["set-cookie"]  # cookie deleted


def test_tokens_from_google_sign_in_work_on_the_api(client, google):
    state, _ = _start(client)
    fragment = _fragment(_callback(client, code="c", state=state))
    response = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {fragment['access_token']}"},
    )
    assert response.status_code == 204


def test_callback_links_an_existing_password_account(client, db, google):
    existing = User(email="ada@example.com", password_hash=hash_password("secret-pass"))
    db.add(existing)
    db.commit()
    state, _ = _start(client)

    fragment = _fragment(_callback(client, code="c", state=state))

    db.refresh(existing)
    assert existing.google_id == "g-123"
    assert existing.password_hash is not None  # password login still works
    assert decode_token(fragment["access_token"], "access") == existing.id
    assert len(db.scalars(select(User).where(User.google_id == "g-123")).all()) == 1


def test_callback_returns_the_same_user_the_second_time(client, db, google):
    first = _fragment(_callback(client, code="c", state=_start(client)[0]))
    second = _fragment(_callback(client, code="c", state=_start(client)[0]))
    assert decode_token(first["access_token"], "access") == decode_token(
        second["access_token"], "access"
    )
    assert len(db.scalars(select(User).where(User.google_id == "g-123")).all()) == 1


def test_returning_google_user_is_found_by_sub_even_if_email_changed(
    client, db, google
):
    user = User(email="old@example.com", google_id="g-123")
    db.add(user)
    db.commit()

    fragment = _fragment(_callback(client, code="c", state=_start(client)[0]))

    assert decode_token(fragment["access_token"], "access") == user.id
    assert len(db.scalars(select(User).where(User.google_id == "g-123")).all()) == 1


def test_callback_without_a_name_leaves_full_name_empty(client, db, google):
    google.profile = GoogleProfile("g-9", "no.name@example.com", True, None)
    _callback(client, code="c", state=_start(client)[0])
    user = db.scalar(select(User).where(User.email == "no.name@example.com"))
    assert user is not None
    assert user.full_name is None


# --- callback: failures -------------------------------------------------------


def test_callback_refuses_an_unverified_email(client, db, google):
    google.profile = GoogleProfile("g-1", "ada@example.com", False, "Ada")
    response = _callback(client, code="c", state=_start(client)[0])
    _assert_failure(response)
    assert db.scalar(select(User).where(User.email == "ada@example.com")) is None


def test_callback_refuses_an_email_linked_to_another_google_account(
    client, db, google
):
    db.add(User(email="ada@example.com", google_id="someone-else"))
    db.commit()
    response = _callback(client, code="c", state=_start(client)[0])
    _assert_failure(response)


def test_callback_with_google_error_param(client, google):
    state, _ = _start(client)
    response = _callback(client, error="access_denied", state=state)
    _assert_failure(response)
    assert google.codes == []


def test_callback_without_code_or_state(client, google):
    _start(client)
    _assert_failure(_callback(client, state="x"))
    _assert_failure(_callback(client, code="c"))


def test_callback_with_a_garbage_state(client, google):
    _start(client)
    _assert_failure(_callback(client, code="c", state="not-a-jwt"))
    assert google.codes == []


def test_callback_with_a_state_signed_by_someone_else(client, google):
    _, nonce = _start(client)
    forged = jwt.encode(
        {
            "type": "oauth_state",
            "nonce": nonce,
            "exp": datetime.now(UTC) + timedelta(minutes=5),
        },
        "another-secret-of-sufficient-length-32b",
        algorithm=ALGORITHM,
    )
    _assert_failure(_callback(client, code="c", state=forged))


def test_callback_with_an_expired_state(client, google):
    _, nonce = _start(client)
    expired = jwt.encode(
        {
            "type": "oauth_state",
            "nonce": nonce,
            "exp": datetime.now(UTC) - timedelta(seconds=1),
        },
        settings.jwt_secret,
        algorithm=ALGORITHM,
    )
    _assert_failure(_callback(client, code="c", state=expired))
    assert google.codes == []


def test_callback_with_an_access_token_as_state(client, google):
    _start(client)
    _assert_failure(_callback(client, code="c", state=create_access_token(1)))


def test_callback_with_a_nonce_that_differs_from_the_cookie(client, google):
    state, _ = _start(client)
    client.cookies.set("oauth_nonce", "someone-elses-nonce", path="/api/v1/auth/oauth")
    _assert_failure(_callback(client, code="c", state=state))
    assert google.codes == []


def test_callback_without_the_cookie(client, google):
    state = create_oauth_state("a-nonce")  # valid state, but this browser has no cookie
    _assert_failure(_callback(client, code="c", state=state))
    assert google.codes == []


def test_callback_with_a_non_ascii_nonce_cookie_does_not_crash(client, google):
    state, _ = _start(client)
    client.cookies.clear()
    response = client.get(
        CALLBACK,
        params={"code": "c", "state": state},
        headers={"cookie": "oauth_nonce=caf\u00e9".encode("latin-1")},
        follow_redirects=False,
    )
    _assert_failure(response)


def test_callback_survives_an_unexpected_crash(client, google):
    def explode(code):
        raise RuntimeError("boom")

    google.exchange_code = explode
    _assert_failure(_callback(client, code="c", state=_start(client)[0]))


def test_google_client_rejects_a_token_body_that_is_not_an_object():
    def handler(request):
        return httpx.Response(200, json=["not", "an", "object"])

    client = GoogleClient(transport=httpx.MockTransport(handler))
    with pytest.raises(GoogleError, match="no access token"):
        client.exchange_code("c")


def test_callback_when_the_token_exchange_fails(client, google, caplog):
    google.fail_exchange = True
    state, _ = _start(client)
    response = _callback(client, code="secret-code", state=state)
    _assert_failure(response)
    assert "token endpoint answered 400" in caplog.text
    assert "secret-code" not in caplog.text


def test_callback_when_userinfo_fails(client, google):
    google.fail_profile = True
    _assert_failure(_callback(client, code="c", state=_start(client)[0]))


def test_callback_when_not_configured(client, google, monkeypatch):
    state, _ = _start(client)
    monkeypatch.setattr(settings, "google_client_secret", "")
    _assert_failure(_callback(client, code="c", state=state))


# --- GoogleClient against a fake HTTP transport -------------------------------


def _transport(token_status=200, userinfo=None, userinfo_status=200, seen=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if request.url.host == "oauth2.googleapis.com":
            if token_status != 200:
                return httpx.Response(token_status, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": "tok", "id_token": "x"})
        if request.url.host == "openidconnect.googleapis.com":
            return httpx.Response(userinfo_status, json=userinfo)
        raise httpx.ConnectError("unexpected host")

    return httpx.MockTransport(handler)


def test_google_client_exchanges_the_code_with_a_form_post():
    seen: list[httpx.Request] = []
    client = GoogleClient(transport=_transport(seen=seen))

    assert client.exchange_code("the-code") == "tok"

    form = parse_qs(seen[0].content.decode())
    assert form == {
        "grant_type": ["authorization_code"],
        "client_id": ["test-client-id"],
        "client_secret": ["test-client-secret"],
        "redirect_uri": [settings.google_redirect_uri],
        "code": ["the-code"],
    }


def test_google_client_reads_the_profile_with_a_bearer_token():
    seen: list[httpx.Request] = []
    info = {"sub": "42", "email": "a@b.co", "email_verified": True, "name": "A B"}
    client = GoogleClient(transport=_transport(userinfo=info, seen=seen))

    profile = client.fetch_profile("tok")

    assert profile == GoogleProfile("42", "a@b.co", True, "A B")
    assert seen[0].headers["authorization"] == "Bearer tok"


@pytest.mark.parametrize(
    "info",
    [
        {"email": "a@b.co", "email_verified": True},  # no sub
        {"sub": "1", "email_verified": True},  # no email
        {"sub": "1", "email": "  ", "email_verified": True},  # blank email
        ["not", "a", "dict"],
    ],
)
def test_google_client_rejects_incomplete_profiles(info):
    client = GoogleClient(transport=_transport(userinfo=info))
    with pytest.raises(GoogleError):
        client.fetch_profile("tok")


@pytest.mark.parametrize("value", [False, "true", None, 1])
def test_only_a_literal_true_counts_as_verified(value):
    info = {"sub": "1", "email": "a@b.co", "email_verified": value}
    client = GoogleClient(transport=_transport(userinfo=info))
    assert client.fetch_profile("tok").email_verified is False


def test_google_client_errors_on_http_failures_and_network_errors():
    with pytest.raises(GoogleError, match="400"):
        GoogleClient(transport=_transport(token_status=400)).exchange_code("c")
    with pytest.raises(GoogleError, match="401"):
        GoogleClient(
            transport=_transport(userinfo_status=401, userinfo={})
        ).fetch_profile("tok")

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("slow", request=request)

    broken = GoogleClient(transport=httpx.MockTransport(boom))
    with pytest.raises(GoogleError, match="ConnectTimeout"):
        broken.exchange_code("c")
    with pytest.raises(GoogleError, match="ConnectTimeout"):
        broken.fetch_profile("tok")
