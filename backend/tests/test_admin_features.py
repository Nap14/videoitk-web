from __future__ import annotations

from typing import Any, Dict

from app.core.database import SessionLocal
from app.models.entities import User, UserFeature


def _account(client, boss, hdr) -> Dict[str, Any]:  # type: ignore[no-untyped-def]
    rows = client.get("/api/admin/features", headers=boss).json()["accounts"]
    return next(a for a in rows if a["email"] == hdr["X-Test-Email"])


def _set(client, boss, uid: int, key: str, enabled: bool):  # type: ignore[no-untyped-def]
    return client.put(f"/api/admin/users/{uid}/features/{key}", headers=boss, json={"enabled": enabled})


def test_features_are_managed_by_the_superadmin_only(client, make_user) -> None:
    for role in ("teacher", "admin"):
        hdr = make_user(role=role)
        with SessionLocal() as db:
            uid = db.query(User).filter(User.email == hdr["X-Test-Email"]).one().id
        assert client.get("/api/admin/features", headers=hdr).status_code == 403
        assert _set(client, hdr, uid, "gradebook", True).status_code == 403  # not even for oneself
    assert client.get("/api/admin/features").status_code == 401


def test_a_feature_opens_for_one_account_and_closes_again(client, make_user) -> None:
    boss, lucky, other = make_user(role="superadmin"), make_user(), make_user()
    uid = _account(client, boss, lucky)["id"]
    r = _set(client, boss, uid, "calendar", True)
    assert r.status_code == 200, r.text
    assert r.json()["account"]["features"] == {"calendar": True, "gradebook": False, "gradebook_autofill": False}
    assert _set(client, boss, uid, "calendar", True).status_code == 200  # twice is fine

    assert client.get("/api/auth/me", headers=lucky).json()["user"]["calendar"]["feature_enabled"] is True
    assert client.get("/api/calendar/aliases", headers=lucky).status_code == 200
    assert client.get("/api/calendar/aliases", headers=other).status_code == 403

    _set(client, boss, uid, "calendar", False)
    assert client.get("/api/calendar/aliases", headers=lucky).status_code == 403


def test_autofill_works_only_together_with_the_gradebook(client, make_user) -> None:
    boss, t = make_user(role="superadmin"), make_user()
    uid = _account(client, boss, t)["id"]
    assert _set(client, boss, uid, "gradebook_autofill", True).status_code == 400
    _set(client, boss, uid, "gradebook", True)
    assert _set(client, boss, uid, "gradebook_autofill", True).json()["account"]["features"]["gradebook_autofill"] is True
    off = _set(client, boss, uid, "gradebook", False).json()["account"]["features"]
    assert off["gradebook"] is False and off["gradebook_autofill"] is False


def test_the_superadmin_always_has_everything(client, make_user) -> None:
    boss = make_user(role="superadmin")
    me = _account(client, boss, boss)
    assert me["locked"] is True and all(me["features"].values())
    assert _set(client, boss, me["id"], "gradebook", False).status_code == 400


def test_unknown_account_or_feature(client, make_user) -> None:
    boss, t = make_user(role="superadmin"), make_user()
    assert _set(client, boss, 10**6, "gradebook", True).status_code == 404
    assert _set(client, boss, _account(client, boss, t)["id"], "nope", True).status_code == 404


def test_deleting_an_account_deletes_its_features(client, make_user, grant_feature) -> None:
    t = make_user()
    grant_feature(t, "gradebook")
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == t["X-Test-Email"]).one()
        uid = u.id
        db.delete(u)
        db.commit()
        assert db.query(UserFeature).filter(UserFeature.user_id == uid).count() == 0
