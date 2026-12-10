"""School setting: the SendPulse page a teacher is sent to for a fresh LMS token."""
from __future__ import annotations

import pytest

from app.services.lms_service import DEFAULT_LMS_TOKEN_PAGE_URL, validate_lms_token_page_url


def _me(client, headers):  # type: ignore[no-untyped-def]
    return client.get("/api/auth/me", headers=headers).json()["user"]


def test_default_page_and_admin_override(client, make_user) -> None:
    admin, teacher = make_user(role="admin"), make_user()
    assert _me(client, teacher)["lms_token_page_url"] == DEFAULT_LMS_TOKEN_PAGE_URL

    url = "https://login.sendpulse.com/education/courses"
    r = client.put("/api/lms/token-page", json={"url": url}, headers=admin)
    assert r.status_code == 200, r.text
    assert r.json() == {"lms_token_page_url": url, "custom": True}
    assert _me(client, teacher)["lms_token_page_url"] == url

    # empty = back to the default
    assert client.put("/api/lms/token-page", json={"url": ""}, headers=admin).json()["custom"] is False
    assert _me(client, teacher)["lms_token_page_url"] == DEFAULT_LMS_TOKEN_PAGE_URL


def test_only_admins_change_it(client, make_user) -> None:
    r = client.put("/api/lms/token-page", json={"url": "https://login.sendpulse.com/"}, headers=make_user())
    assert r.status_code == 403


@pytest.mark.parametrize(
    "url",
    [
        "http://login.sendpulse.com/",          # not https
        "https://evil.example.com/",            # not SendPulse
        "https://sendpulse.com.evil.io/",       # look-alike host
        "javascript:alert(1)",
        "https://login.sendpulse.com/ x",       # whitespace
    ],
)
def test_rejects_non_sendpulse_pages(client, make_user, url: str) -> None:
    assert validate_lms_token_page_url(url)
    r = client.put("/api/lms/token-page", json={"url": url}, headers=make_user(role="admin"))
    assert r.status_code == 400


@pytest.mark.parametrize("url", ["https://login.sendpulse.com/", "https://sendpulse.ua/edu", "https://edu.sendpulse.com/school/1?x=2"])
def test_accepts_sendpulse_pages(url: str) -> None:
    assert validate_lms_token_page_url(url) is None
