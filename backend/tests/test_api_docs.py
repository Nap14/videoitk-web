"""Swagger (/docs) must stay useful: every endpoint has a name and says who may call it."""
from __future__ import annotations

import secrets
from typing import Any, Dict, Iterator, Tuple

import pytest
from fastapi.testclient import TestClient

from app.api import (
    admin,
    admin_covers,
    api_docs,
    auth,
    calendar,
    error_guides,
    gradebook,
    lms,
    schedule,
    thumbnails,
    uploads,
    youtube,
)
from app.core.config import settings
from app.core.security import LOGIN_MAX_FAILURES, LoginRateLimiter
from app.main import app


def _operations() -> Iterator[Tuple[str, Dict[str, Any]]]:
    for path, methods in app.openapi()["paths"].items():
        for method, op in methods.items():
            yield f"{method.upper()} {path}", op


def test_every_endpoint_is_described() -> None:
    for module in (admin, admin_covers, auth, calendar, error_guides, gradebook, lms, schedule, thumbnails, uploads, youtube):
        for route in module.router.routes:
            assert route.summary, f"{route.path}: add a summary"  # otherwise Swagger shows the function's name
    for name, op in _operations():
        assert "**Access:**" in op["description"], name


def test_every_group_is_described() -> None:
    described = {t["name"] for t in app.openapi()["tags"]}
    used = {tag for _, op in _operations() for tag in op["tags"]}
    assert used == described


def test_access_matches_the_real_checks(client: TestClient, make_user) -> None:  # type: ignore[no-untyped-def]
    """What the page promises is what the server does, for every GET without parameters."""
    teacher = make_user("teacher")
    checked = 0
    for name, op in _operations():
        method, path = name.split(" ")
        if method != "GET" or "{" in path or any(p.get("required") for p in op.get("parameters", [])):
            continue
        access = op["description"].split("**Access:** ")[1]
        anonymous = client.get(path, follow_redirects=False).status_code
        assert (anonymous == 401) == (access != "no sign-in"), name
        if access != "no sign-in":
            closed = access != "any signed-in user"
            assert (client.get(path, headers=teacher).status_code == 403) == closed, name
        checked += 1
    assert checked > 15


@pytest.fixture
def docs_login(monkeypatch: pytest.MonkeyPatch) -> Tuple[str, str]:
    """Random on every run: nothing in the code looks like a real password."""
    login, password = secrets.token_hex(4), secrets.token_urlsafe(12)
    monkeypatch.setattr(settings, "SWAGGER_LOGIN", login)
    monkeypatch.setattr(settings, "SWAGGER_PASSWORD", password)
    monkeypatch.setattr(api_docs, "_limiter", LoginRateLimiter())
    return login, password


def test_docs_ask_for_the_login_and_password(client: TestClient, docs_login: Tuple[str, str]) -> None:
    login, password = docs_login
    wrong = secrets.token_hex(4)
    for path, marker in (("/docs", "swagger-ui"), ("/openapi.json", "/api/uploads/init")):
        asked = client.get(path)
        assert asked.status_code == 401 and asked.headers["www-authenticate"].startswith("Basic ")
        assert client.get(path, auth=(login, wrong)).status_code == 401
        assert client.get(path, auth=(wrong, password)).status_code == 401
        page = client.get(path, auth=docs_login)
        assert page.status_code == 200 and marker in page.text
    assert client.get("/redoc").status_code == 404


def test_docs_password_cannot_be_guessed(client: TestClient, docs_login: Tuple[str, str]) -> None:
    for _ in range(LOGIN_MAX_FAILURES):
        assert client.get("/docs", auth=(docs_login[0], secrets.token_hex(4))).status_code == 401
    assert client.get("/docs", auth=docs_login).status_code == 429


@pytest.mark.parametrize("missing", ["SWAGGER_LOGIN", "SWAGGER_PASSWORD"])
def test_docs_are_closed_until_both_are_set(
    client: TestClient, docs_login: Tuple[str, str], monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    monkeypatch.setattr(settings, missing, "")
    for path in ("/docs", "/openapi.json"):
        assert client.get(path, auth=docs_login).status_code == 404
        assert client.get(path, auth=("", "")).status_code == 404
