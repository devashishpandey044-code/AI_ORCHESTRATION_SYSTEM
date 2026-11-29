"""The sign-in limits, through the real routes.

Every other test runs with the limits off (see the autouse fixture in conftest.py); these
tests switch on small limits of their own.
"""

import uuid

import pytest

from app.core import ratelimit
from app.core.ratelimit import AuthLimits, SlidingWindow

PASSWORD = "correct-horse-battery-9"


@pytest.fixture
def limits(monkeypatch):
    tight = AuthLimits(
        register_per_ip=SlidingWindow(3, 3600),
        login_per_ip=SlidingWindow(100, 300),
        failures_per_email=SlidingWindow(3, 900),
    )
    monkeypatch.setattr(ratelimit, "AUTH", tight)
    return tight


def _email() -> str:
    return f"limit-{uuid.uuid4().hex[:8]}@example.com"


def _register(client, email):
    return client.post(
        "/auth/register", json={"email": email, "password": PASSWORD, "consent": True}
    )


def _login(client, email, password=PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def test_repeated_failures_lock_the_email(client, limits):
    email = _email()
    assert _register(client, email).status_code == 201
    for _ in range(3):
        assert _login(client, email, "wrong-password-1").status_code == 401
    locked = _login(client, email, "wrong-password-1")
    assert locked.status_code == 429
    assert int(locked.headers["retry-after"]) > 0
    # Even the right password is refused while locked, or the lock would be no use.
    assert _login(client, email).status_code == 429


def test_lock_is_per_email(client, limits):
    locked, other = _email(), _email()
    for email in (locked, other):
        assert _register(client, email).status_code == 201
    for _ in range(3):
        _login(client, locked, "wrong-password-1")
    assert _login(client, locked).status_code == 429
    assert _login(client, other).status_code == 200


def test_unknown_emails_lock_the_same_way(client, limits):
    """A lockout that only real accounts got would tell an attacker which emails exist."""
    email = _email()
    for _ in range(3):
        assert _login(client, email, "wrong-password-1").status_code == 401
    assert _login(client, email, "wrong-password-1").status_code == 429


def test_email_case_does_not_dodge_the_lock(client, limits):
    email = _email()
    assert _register(client, email).status_code == 201
    for variant in (email, email.upper(), email.title()):
        _login(client, variant, "wrong-password-1")
    assert _login(client, email).status_code == 429


def test_a_good_sign_in_clears_the_failures(client, limits):
    email = _email()
    assert _register(client, email).status_code == 201
    for _ in range(2):
        _login(client, email, "wrong-password-1")
    assert _login(client, email).status_code == 200
    for _ in range(2):
        assert _login(client, email, "wrong-password-1").status_code == 401
    assert _login(client, email).status_code == 200


def test_sign_ins_per_address_are_limited(client, monkeypatch):
    monkeypatch.setattr(
        ratelimit,
        "AUTH",
        AuthLimits(SlidingWindow(None, 1), SlidingWindow(2, 300), SlidingWindow(None, 1)),
    )
    email = _email()
    assert _register(client, email).status_code == 201
    assert _login(client, email).status_code == 200
    assert _login(client, _email(), "wrong-password-1").status_code == 401
    refused = _login(client, email)
    assert refused.status_code == 429
    assert "retry-after" in refused.headers


def test_sign_ups_per_address_are_limited(client, limits):
    for _ in range(3):
        assert _register(client, _email()).status_code == 201
    refused = _register(client, _email())
    assert refused.status_code == 429
    assert "retry-after" in refused.headers
