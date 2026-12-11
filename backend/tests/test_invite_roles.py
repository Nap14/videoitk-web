"""Invite types: teacher / admin (single-use registration) and preview (reusable demo link, no account)."""
from __future__ import annotations

import secrets

PASSWORD = f"Test{secrets.token_hex(6)}9"  # generated per run, no fixed secret in the repo


def _invite(client, headers, **body):  # type: ignore[no-untyped-def]
    return client.post("/api/auth/invites", json=body, headers=headers)


def _register(client, token: str, email: str):  # type: ignore[no-untyped-def]
    return client.post(
        "/api/auth/register",
        json={"email": email, "name": "Новий", "password": PASSWORD, "invite_token": token},
    )


def test_default_invite_registers_a_teacher(client, make_user) -> None:
    r = _invite(client, make_user(role="admin"))
    assert r.status_code == 200, r.text
    assert r.json()["invite"]["role"] == "teacher"
    token = r.json()["token"]
    assert client.get(f"/api/auth/invites/{token}").json()["role"] == "teacher"
    reg = _register(client, token, "new.teacher.role@itk.ua")
    assert reg.status_code == 200, reg.text
    assert reg.json()["user"]["role"] == "teacher"


def test_admin_invites_only_from_superadmin(client, make_user) -> None:
    assert _invite(client, make_user(role="admin"), role="admin").status_code == 403

    r = _invite(client, make_user(role="superadmin"), role="admin")
    assert r.status_code == 200, r.text
    reg = _register(client, r.json()["token"], "new.admin.role@itk.ua")
    assert reg.status_code == 200, reg.text
    assert reg.json()["user"]["role"] == "admin"
    assert reg.json()["user"]["is_admin"] is True


def test_preview_link_is_reusable_and_never_registers(client, make_user) -> None:
    r = _invite(client, make_user(role="admin"), role="preview", email="ignored@itk.ua")
    assert r.status_code == 200, r.text
    assert r.json()["invite"]["email"] is None  # not tied to an address
    token = r.json()["token"]

    for _ in range(3):  # opened by several people / several times
        check = client.get(f"/api/auth/invites/{token}")
        assert check.status_code == 200
        assert check.json()["role"] == "preview"

    reg = _register(client, token, "preview.person@itk.ua")
    assert reg.status_code == 403
    assert client.get(f"/api/auth/invites/{token}").status_code == 200  # still active


def test_revoked_preview_link_stops_working(client, make_user) -> None:
    admin = make_user(role="admin")
    r = _invite(client, admin, role="preview")
    token, inv_id = r.json()["token"], r.json()["invite"]["id"]
    assert client.delete(f"/api/auth/invites/{inv_id}", headers=admin).status_code == 200
    assert client.get(f"/api/auth/invites/{token}").status_code == 404


def test_unknown_role_rejected(client, make_user) -> None:
    assert _invite(client, make_user(role="superadmin"), role="superadmin").status_code == 422
