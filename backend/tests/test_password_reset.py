import re
import ssl
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.security import (
    ALGORITHM,
    create_access_token,
    create_oauth_state,
    create_refresh_token,
    create_reset_token,
    hash_password,
)
from app.models.user import User

FORGOT = "/api/v1/auth/forgot-password"
RESET = "/api/v1/auth/reset-password"
LOGIN = "/api/v1/auth/login"
SAME_MESSAGE = "If an account exists for this email, a reset link has been sent."
OLD = "old-password-1"
NEW = "brand-new-password"


@pytest.fixture
def user(db) -> User:
    user = User(email="ada@example.com", password_hash=hash_password(OLD))
    db.add(user)
    db.commit()
    return user


def _token_from(email: dict) -> str:
    link = re.search(r"https?://\S+", email["text"]).group(0)
    parts = urlsplit(link)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == (
        f"{settings.frontend_url}/reset-password"
    )
    return parse_qs(parts.query)["token"][0]


def _login(client, password, email="ada@example.com"):
    return client.post(LOGIN, json={"email": email, "password": password})


def _reset(client, token, password=NEW):
    return client.post(RESET, json={"token": token, "password": password})


def _assert_error(response, status, code, field=None):
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert error["code"] == code
    assert error["message"]
    assert error.get("field") == field


# --- forgot-password ------------------------------------------------------------


def test_forgot_password_answers_identically_for_every_kind_of_email(
    client, db, user, sent_emails
):
    db.add(User(email="gina@example.com", google_id="g-1"))  # Google-only
    db.commit()

    responses = [
        client.post(FORGOT, json={"email": email})
        for email in ("ada@example.com", "nobody@example.com", "gina@example.com")
    ]

    for response in responses:
        assert response.status_code == 202
        assert response.json() == {"message": SAME_MESSAGE}
    # Existing users (password and Google-only) get an email, the unknown one does not
    assert sorted(mail["to"] for mail in sent_emails) == [
        "ada@example.com",
        "gina@example.com",
    ]


def test_forgot_password_email_content_and_case_insensitive_lookup(
    client, user, sent_emails
):
    client.post(FORGOT, json={"email": "  ADA@Example.com "})

    assert len(sent_emails) == 1
    mail = sent_emails[0]
    assert mail["to"] == "ada@example.com"
    assert mail["subject"]
    assert f"{settings.reset_token_minutes} minutes" in mail["text"]
    assert "ignore this email" in mail["text"]
    assert _token_from(mail)


def test_forgot_password_rejects_a_malformed_email(client, sent_emails):
    response = client.post(FORGOT, json={"email": "not-an-email"})
    _assert_error(response, 422, "VALIDATION_ERROR", "email")
    assert sent_emails == []


def test_forgot_password_per_email_limit_still_answers_202_without_sending(
    client, user, sent_emails, rate_limit_on
):
    responses = [client.post(FORGOT, json={"email": user.email}) for _ in range(4)]

    assert [r.status_code for r in responses] == [202] * 4
    assert all(r.json() == {"message": SAME_MESSAGE} for r in responses)
    assert len(sent_emails) == 3  # 3 per 15 minutes per email


def test_forgot_password_unknown_email_is_counted_like_a_known_one(
    client, sent_emails, rate_limit_on
):
    # Same behaviour from outside whether or not the account exists
    for _ in range(4):
        assert client.post(FORGOT, json={"email": "ghost@example.com"}).status_code == 202
    assert sent_emails == []


# --- reset-password -------------------------------------------------------------


def test_reset_with_a_link_from_the_email_changes_the_password(
    client, user, sent_emails
):
    client.post(FORGOT, json={"email": user.email})
    token = _token_from(sent_emails[0])

    response = _reset(client, token)

    assert response.status_code == 204
    assert response.content == b""
    assert _login(client, OLD).status_code == 401
    assert _login(client, NEW).status_code == 200


def test_reset_token_is_single_use(client, user):
    token = create_reset_token(user.id, user.password_hash)

    assert _reset(client, token).status_code == 204
    _assert_error(_reset(client, token, "another-password"), 400, "INVALID_RESET_TOKEN")
    assert _login(client, NEW).status_code == 200


def test_google_only_user_can_set_a_password_and_then_use_both(client, db):
    gina = User(email="gina@example.com", google_id="g-1")
    db.add(gina)
    db.commit()
    token = create_reset_token(gina.id, gina.password_hash)

    assert _reset(client, token).status_code == 204

    assert _login(client, NEW, "gina@example.com").status_code == 200
    db.refresh(gina)
    assert gina.google_id == "g-1"
    _assert_error(_reset(client, token), 400, "INVALID_RESET_TOKEN")


def test_a_newer_link_does_not_survive_a_reset_with_an_older_one(client, user):
    first = create_reset_token(user.id, user.password_hash)
    second = create_reset_token(user.id, user.password_hash)
    assert _reset(client, first).status_code == 204
    _assert_error(_reset(client, second), 400, "INVALID_RESET_TOKEN")


def test_expired_reset_token(client, user, monkeypatch):
    monkeypatch.setattr(settings, "reset_token_minutes", -1)
    token = create_reset_token(user.id, user.password_hash)
    _assert_error(_reset(client, token), 400, "INVALID_RESET_TOKEN")
    assert _login(client, OLD).status_code == 200


def _forge(user_id, token_type="reset", pwd="x", secret=None, omit=()):
    payload = {
        "sub": str(user_id),
        "type": token_type,
        "pwd": pwd,
        "exp": datetime.now(UTC) + timedelta(minutes=5),
    }
    for key in omit:
        payload.pop(key)
    return jwt.encode(payload, secret or settings.jwt_secret, algorithm=ALGORITHM)


def test_tampered_reset_tokens(client, user):
    good = create_reset_token(user.id, user.password_hash)
    header, payload, signature = good.split(".")
    flipped = "A" if signature[0] != "A" else "B"
    cases = {
        "bad signature": f"{header}.{payload}.{flipped}{signature[1:]}",
        "garbage": "not-a-jwt",
        "empty": "",
        "other secret": _forge(user.id, secret="a-different-secret-of-32-bytes-long!!"),
        "no pwd claim": _forge(user.id, omit=("pwd",)),
        "unsigned": jwt.encode({"sub": str(user.id), "type": "reset"}, None, "none"),
    }
    for name, token in cases.items():
        response = _reset(client, token)
        assert response.status_code == 400, name
        assert response.json()["error"]["code"] == "INVALID_RESET_TOKEN", name
    assert _login(client, OLD).status_code == 200


def test_reset_token_for_a_user_that_no_longer_exists(client, user):
    token = create_reset_token(user.id + 100000, user.password_hash)
    _assert_error(_reset(client, token), 400, "INVALID_RESET_TOKEN")


def test_reset_token_with_the_wrong_pwd_claim(client, user):
    token = create_reset_token(user.id, hash_password("some-other-password"))
    _assert_error(_reset(client, token), 400, "INVALID_RESET_TOKEN")


@pytest.mark.parametrize(
    "make_token",
    [
        lambda u: create_access_token(u.id),
        lambda u: create_refresh_token(u.id),
        lambda u: create_oauth_state("nonce"),
    ],
    ids=["access", "refresh", "oauth_state"],
)
def test_other_kinds_of_token_cannot_reset_a_password(client, user, make_token):
    _assert_error(_reset(client, make_token(user)), 400, "INVALID_RESET_TOKEN")
    assert _login(client, OLD).status_code == 200


def test_a_reset_token_is_not_an_access_token(client, user):
    token = create_reset_token(user.id, user.password_hash)
    response = client.post(
        "/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"}
    )
    _assert_error(response, 401, "INVALID_TOKEN")
    response = client.post("/api/v1/auth/refresh", json={"refresh_token": token})
    _assert_error(response, 401, "INVALID_TOKEN")


def test_new_password_must_differ_from_the_current_one(client, user):
    token = create_reset_token(user.id, user.password_hash)

    response = _reset(client, token, OLD)

    _assert_error(response, 422, "PASSWORD_REUSED", "password")
    assert (
        response.json()["error"]["message"]
        == "Your new password should be different from your current password."
    )
    # The token was not used up by the refusal
    assert _reset(client, token).status_code == 204


@pytest.mark.parametrize("password", ["short", "x" * 7, "x" * 129, ""])
def test_new_password_length_is_validated(client, user, password):
    token = create_reset_token(user.id, user.password_hash)
    _assert_error(_reset(client, token, password), 422, "VALIDATION_ERROR", "password")
    assert _login(client, OLD).status_code == 200


@pytest.mark.parametrize("password", ["x" * 8, "y" * 128])
def test_new_password_length_boundaries_are_accepted(client, user, password):
    token = create_reset_token(user.id, user.password_hash)
    assert _reset(client, token, password).status_code == 204


def test_reset_requires_a_token_and_a_password(client):
    for body in ({}, {"token": "t"}, {"password": NEW}):
        assert client.post(RESET, json=body).status_code == 422


# --- email sending ------------------------------------------------------------


def test_dev_mode_without_smtp_logs_the_email(caplog, monkeypatch):
    from app.services import email as email_service

    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "environment", "development")
    with caplog.at_level("INFO"):
        email_service.send_password_reset_email("ada@example.com", "http://x/y?token=T")
    assert "http://x/y?token=T" in caplog.text


def test_outside_development_without_smtp_logs_an_error_without_the_link(
    caplog, monkeypatch
):
    from app.services import email as email_service

    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "environment", "production")
    with caplog.at_level("INFO"):
        email_service.send_password_reset_email("ada@example.com", "http://x/y?token=T")
    assert "SMTP not configured, reset email not sent" in caplog.text
    assert "token=T" not in caplog.text
    assert "ada@example.com" not in caplog.text


class _FakeSMTP:
    instances: list["_FakeSMTP"] = []
    fail = False

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port, self.timeout = host, port, timeout
        self.context = context
        self.calls: list[str] = []
        self.message = None
        _FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        self.context = context
        self.calls.append("starttls")

    def login(self, user, password):
        self.calls.append(f"login:{user}")

    def send_message(self, message):
        if _FakeSMTP.fail:
            raise OSError("connection refused")
        self.calls.append("send")
        self.message = message


@pytest.fixture
def fake_smtp(monkeypatch):
    _FakeSMTP.instances = []
    _FakeSMTP.fail = False
    monkeypatch.setattr("smtplib.SMTP", _FakeSMTP)
    monkeypatch.setattr("smtplib.SMTP_SSL", _FakeSMTP)
    monkeypatch.setattr(settings, "smtp_host", "smtp.test")
    monkeypatch.setattr(settings, "smtp_user", "")
    return _FakeSMTP


def test_smtp_587_uses_starttls_and_login_when_a_user_is_set(fake_smtp, monkeypatch):
    from app.services import email as email_service

    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_user", "mailer")
    email_service.send_email("ada@example.com", "Hi", "Body")

    smtp = fake_smtp.instances[0]
    assert (smtp.host, smtp.port, smtp.timeout) == ("smtp.test", 587, 10)
    assert smtp.calls == ["starttls", "login:mailer", "send"]
    assert smtp.context is not None and smtp.context.verify_mode == ssl.CERT_REQUIRED
    assert smtp.message["To"] == "ada@example.com"
    assert smtp.message["From"] == settings.smtp_from
    assert smtp.message["Subject"] == "Hi"


def test_smtp_465_uses_ssl_without_starttls_and_skips_login_without_user(
    fake_smtp, monkeypatch
):
    from app.services import email as email_service

    monkeypatch.setattr(settings, "smtp_port", 465)
    email_service.send_email("ada@example.com", "Hi", "Body")
    smtp = fake_smtp.instances[0]
    assert smtp.calls == ["send"]
    assert smtp.context is not None and smtp.context.verify_mode == ssl.CERT_REQUIRED


def test_smtp_failure_is_logged_not_raised_and_hides_the_link(
    fake_smtp, caplog, monkeypatch
):
    from app.services import email as email_service

    monkeypatch.setattr(settings, "smtp_port", 587)
    fake_smtp.fail = True
    email_service.send_password_reset_email("ada@example.com", "http://x/y?token=SECRET")
    assert "Could not send email" in caplog.text
    assert "SECRET" not in caplog.text


def test_forgot_password_still_answers_202_when_sending_fails(
    client, user, fake_smtp, monkeypatch
):
    monkeypatch.setattr(settings, "smtp_port", 587)
    fake_smtp.fail = True
    response = client.post(FORGOT, json={"email": user.email})
    assert response.status_code == 202
    assert response.json() == {"message": SAME_MESSAGE}


def test_password_hash_is_what_changed(client, db, user):
    before = user.password_hash
    _reset(client, create_reset_token(user.id, before))
    refreshed = db.scalar(select(User).where(User.id == user.id))
    db.refresh(refreshed)
    assert refreshed.password_hash != before
    assert refreshed.password_hash.startswith("$argon2")
