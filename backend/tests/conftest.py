from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Callable, Dict, Iterator

# Point DATA_DIR / DATABASE_URL to a clean temp dir BEFORE importing the app.
_TMP_DIR = tempfile.mkdtemp(prefix="videoitk_test_")
os.environ["DATA_DIR"] = _TMP_DIR
# TEST_DATABASE_URL=postgresql+psycopg2://... runs the suite on an (empty, throwaway) Postgres DB
os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL") or f"sqlite:///{Path(_TMP_DIR) / 'test.db'}"
os.environ.pop("JWT_SECRET", None)
os.environ.pop("SECRET_ENCRYPTION_KEY", None)
os.environ.pop("PUBLIC_BASE_URL", None)
os.environ["CORS_ORIGINS"] = "http://localhost:5173,http://localhost:8080"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.core.security import hash_password, login_rate_limiter  # noqa: E402
from app.main import app  # noqa: E402
from app.models.entities import User, UserFeature  # noqa: E402

DEFAULT_PASSWORD = "password123"


@pytest.fixture(scope="session")
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:  # context manager runs the lifespan -> migrations
        yield c


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> Iterator[None]:
    login_rate_limiter._failures.clear()
    yield
    login_rate_limiter._failures.clear()


_counter = {"n": 0}


@pytest.fixture
def make_user(client: TestClient) -> Callable[..., Dict[str, str]]:
    """Creates a user directly in the DB (like the admin CLI) and returns auth headers."""

    def _make(role: str = "teacher", timezone: str = "Europe/Kyiv", email: str | None = None) -> Dict[str, str]:
        _counter["n"] += 1
        email = email or f"user{_counter['n']}_{role}@itk.ua"
        with SessionLocal() as db:
            db.add(
                User(
                    email=email,
                    name=f"User {_counter['n']}",
                    password_hash=hash_password(DEFAULT_PASSWORD),
                    role=role,
                    timezone=timezone,
                )
            )
            db.commit()
        r = client.post("/api/auth/login", json={"email": email, "password": DEFAULT_PASSWORD})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}", "X-Test-Email": email}

    return _make


@pytest.fixture
def grant_feature() -> Callable[[Dict[str, str], str], None]:
    """Turns a feature on for an account, like the superadmin does in «Керування»."""

    def _grant(hdr: Dict[str, str], key: str) -> None:
        with SessionLocal() as db:
            user = db.query(User).filter(User.email == hdr["X-Test-Email"]).one()
            db.add(UserFeature(user_id=user.id, feature=key))
            db.commit()

    return _grant
