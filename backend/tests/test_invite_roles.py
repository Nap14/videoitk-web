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


def _status(client, headers, inv_id: int):  # type: ignore[no-untyped-def]
    items = client.get("/api/auth/invites", headers=headers).json()["invites"]
    return next((i["status"], i["used_count"], i["max_uses"]) for i in items if i["id"] == inv_id)


def test_one_invite_for_several_teachers(client, make_user) -> None:
    admin = make_user(role="admin")
    created = _invite(client, admin, max_uses=2).json()
    token, inv_id = created["token"], created["invite"]["id"]

    assert _register(client, token, "several.1@itk.ua").status_code == 200
    assert _status(client, admin, inv_id) == ("active", 1, 2)
    assert _register(client, token, "several.1@itk.ua").status_code == 409  # a failed attempt takes no place
    assert _register(client, token, "several.2@itk.ua").status_code == 200
    assert _status(client, admin, inv_id) == ("used", 2, 2)
    assert _register(client, token, "several.3@itk.ua").status_code == 403


def test_partly_used_invite_can_be_revoked(client, make_user) -> None:
    admin = make_user(role="admin")
    created = _invite(client, admin, max_uses=5).json()
    assert _register(client, created["token"], "revoke.1@itk.ua").status_code == 200
    r = client.delete(f"/api/auth/invites/{created['invite']['id']}", headers=admin)
    assert r.json()["invite"]["status"] == "revoked"
    assert _register(client, created["token"], "revoke.2@itk.ua").status_code == 403


def test_several_people_only_for_teachers_without_an_address(client, make_user) -> None:
    sa = make_user(role="superadmin")
    assert _invite(client, sa, max_uses=2, email="x@itk.ua").status_code == 400
    assert _invite(client, sa, max_uses=2, role="admin").status_code == 400
    assert _invite(client, sa, max_uses=0).status_code == 422
    assert _invite(client, sa, max_uses=51).status_code == 422


def test_the_last_place_is_taken_once(client, make_user) -> None:
    """Both requests saw a free place; only one may take it."""
    from app.core.database import SessionLocal
    from app.models.entities import Invite, User
    from app.services.invite_service import take_invite_place

    inv_id = _invite(client, make_user(role="admin")).json()["invite"]["id"]
    with SessionLocal() as a, SessionLocal() as b:
        seen_a, seen_b = a.get(Invite, inv_id), b.get(Invite, inv_id)
        user_a, user_b = a.query(User).first(), b.query(User).first()
        assert seen_a.used_count == seen_b.used_count == 0
        b.commit()  # end b's read transaction, keep the stale invite object in hand
        assert take_invite_place(a, seen_a, user_a) is True
        a.commit()
        assert take_invite_place(b, seen_b, user_b) is False
