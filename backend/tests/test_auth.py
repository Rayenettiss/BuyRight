from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi import Depends
from sqlalchemy import select

from app.core.config import settings
from app.core.deps import get_current_user
from app.core.security import ALGORITHM, hash_password
from app.main import app
from app.models.user import User

PASSWORD = "correct-horse"


@app.get("/__test__/whoami")
def _whoami(user: User = Depends(get_current_user)) -> dict:
    return {"id": user.id, "email": user.email}


def _register(client, email="ada@example.com", password=PASSWORD):
    return client.post(
        "/api/v1/auth/register", json={"email": email, "password": password}
    )


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _forge(token_type="access", user_id=1, lifetime=timedelta(minutes=5), secret=None):
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(user_id),
            "type": token_type,
            "iat": now,
            "exp": now + lifetime,
        },
        secret or settings.jwt_secret,
        algorithm=ALGORITHM,
    )


def _assert_error(response, status, code, field=None):
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert error["code"] == code
    assert error["message"]
    assert error.get("field") == field
    return error


# --- register ---------------------------------------------------------------


def test_register_returns_user_and_tokens(client, db):
    response = _register(client, "  Ada@Example.COM ")
    assert response.status_code == 201
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"] and body["refresh_token"]
    assert body["user"]["email"] == "ada@example.com"
    assert body["user"]["role"] == "user"
    assert body["user"]["setup_completed"] is False
    assert "password_hash" not in body["user"]
    assert "\"password\"" not in response.text  # has_password is only a boolean

    stored = db.scalar(select(User).where(User.email == "ada@example.com"))
    assert stored is not None
    assert stored.password_hash != PASSWORD
    assert stored.password_hash.startswith("$argon2")


@pytest.mark.parametrize("second_email", ["ada@example.com", "ADA@Example.com"])
def test_register_duplicate_email_is_409(client, second_email):
    assert _register(client).status_code == 201
    _assert_error(_register(client, second_email), 409, "EMAIL_ALREADY_REGISTERED", "email")


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({"email": "not-an-email", "password": PASSWORD}, "email"),
        ({"email": "", "password": PASSWORD}, "email"),
        ({"email": "ada@example.com", "password": "short"}, "password"),
        ({"email": "ada@example.com", "password": "x" * 7}, "password"),
        ({"email": "ada@example.com", "password": "x" * 129}, "password"),
        ({"email": "ada@example.com"}, "password"),
        ({"password": PASSWORD}, "email"),
    ],
)
def test_register_validation_errors(client, payload, field):
    response = client.post("/api/v1/auth/register", json=payload)
    _assert_error(response, 422, "VALIDATION_ERROR", field)


# --- login ------------------------------------------------------------------


def test_login_success_and_email_is_case_insensitive(client):
    _register(client)
    response = client.post(
        "/api/v1/auth/login", json={"email": " ADA@example.com", "password": PASSWORD}
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"access_token", "refresh_token", "token_type"}
    me = client.get("/__test__/whoami", headers=_bearer(body["access_token"]))
    assert me.json()["email"] == "ada@example.com"


@pytest.mark.parametrize(
    ("email", "password"),
    [
        ("ada@example.com", "wrong-password"),
        ("nobody@example.com", PASSWORD),
        ("google@example.com", PASSWORD),  # Google-only account, no password
    ],
)
def test_login_bad_credentials_are_identical(client, db, email, password):
    _register(client)
    db.add(User(email="google@example.com", google_id="g-123"))
    db.commit()
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    error = _assert_error(response, 401, "INVALID_CREDENTIALS")
    assert error["message"] == "Invalid email or password"


def test_login_invalid_email_format_is_422(client):
    response = client.post(
        "/api/v1/auth/login", json={"email": "nope", "password": PASSWORD}
    )
    _assert_error(response, 422, "VALIDATION_ERROR", "email")


# --- refresh ----------------------------------------------------------------


def test_refresh_returns_full_new_pair(client):
    tokens = _register(client).json()
    response = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["access_token"] and body["refresh_token"]
    me = client.get("/__test__/whoami", headers=_bearer(body["access_token"]))
    assert me.status_code == 200


def test_refresh_rejects_access_token(client):
    tokens = _register(client).json()
    response = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": tokens["access_token"]}
    )
    _assert_error(response, 401, "INVALID_TOKEN")


@pytest.mark.parametrize(
    "make_token",
    [
        lambda uid: _forge("refresh", uid, timedelta(seconds=-10)),  # expired
        lambda uid: "garbage",  # malformed
        lambda uid: _forge("refresh", uid, secret="a-different-secret-key-of-32-bytes!"),
        lambda uid: _forge("refresh", uid + 999),  # user no longer exists
    ],
)
def test_refresh_rejects_bad_tokens(client, make_token):
    user_id = _register(client).json()["user"]["id"]
    response = client.post(
        "/api/v1/auth/refresh", json={"refresh_token": make_token(user_id)}
    )
    _assert_error(response, 401, "INVALID_TOKEN")


# --- get_current_user / logout (rule 19) -----------------------------------


def test_logout_with_valid_access_token_is_204(client):
    tokens = _register(client).json()
    response = client.post(
        "/api/v1/auth/logout", headers=_bearer(tokens["access_token"])
    )
    assert response.status_code == 204
    assert response.content == b""


def test_get_current_user_returns_exactly_the_token_owner(client):
    first = _register(client, "first@example.com").json()
    second = _register(client, "second@example.com").json()
    for tokens in (first, second):
        me = client.get("/__test__/whoami", headers=_bearer(tokens["access_token"]))
        assert me.status_code == 200
        assert me.json() == {"id": tokens["user"]["id"], "email": tokens["user"]["email"]}
    assert first["user"]["id"] != second["user"]["id"]


@pytest.mark.parametrize("path", ["/api/v1/auth/logout", "/__test__/whoami"])
@pytest.mark.parametrize(
    ("scenario", "header", "code"),
    [
        ("no token", None, "NOT_AUTHENTICATED"),
        ("malformed token", "Bearer not-a-jwt", "INVALID_TOKEN"),
        ("wrong scheme", "Basic abc", "NOT_AUTHENTICATED"),
        ("expired", "expired", "INVALID_TOKEN"),
        ("wrong secret", "wrong-secret", "INVALID_TOKEN"),
        ("tampered", "tampered", "INVALID_TOKEN"),
        ("refresh token as access", "refresh", "INVALID_TOKEN"),
        ("user deleted", "ghost", "INVALID_TOKEN"),
    ],
)
def test_protected_routes_reject_bad_tokens(client, path, scenario, header, code):
    tokens = _register(client).json()
    user_id = tokens["user"]["id"]
    headers = {}
    if header == "expired":
        headers = _bearer(_forge("access", user_id, timedelta(seconds=-10)))
    elif header == "wrong-secret":
        headers = _bearer(
            _forge("access", user_id, secret="a-different-secret-key-of-32-bytes!")
        )
    elif header == "tampered":
        # Valid token for user A with the payload swapped for user B's id
        head, _payload, sig = tokens["access_token"].split(".")
        forged_payload = _forge("access", user_id + 1).split(".")[1]
        headers = _bearer(f"{head}.{forged_payload}.{sig}")
    elif header == "refresh":
        headers = _bearer(tokens["refresh_token"])
    elif header == "ghost":
        headers = _bearer(_forge("access", user_id + 999))
    elif header is not None:
        headers = {"Authorization": header}

    method = client.post if path.endswith("logout") else client.get
    _assert_error(method(path, headers=headers), 401, code)


def test_password_is_never_returned_or_stored_plain(client, db):
    _register(client)
    user = db.scalar(select(User))
    assert user.password_hash == user.password_hash.strip()
    assert user.password_hash != PASSWORD
    assert hash_password(PASSWORD) != user.password_hash  # salted
