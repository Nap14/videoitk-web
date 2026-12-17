from __future__ import annotations

ADMIN = "/api/admin/error-guides"


def _find(client, hdr, text: str) -> dict:
    r = client.post("/api/error-guides/find", headers=hdr, json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def _guide(phrase: str, title: str = "Нова помилка") -> dict:
    return {"title": title, "phrases": [phrase], "steps": ["Крок 1", " Крок   2 ", ""]}


def test_a_teacher_gets_the_guide_for_a_known_error(client, make_user) -> None:
    t = make_user()
    got = _find(client, t, "Помилка API  SendPulse (409): Lesson is being edited")["guide"]
    assert got["title"] == "Урок зараз відкритий у SendPulse" and len(got["steps"]) == 2
    assert _find(client, t, "YouTube не створив сесію (400): The user has exceeded the number of videos they may upload")[
        "guide"
    ]["title"] == "Вичерпано ліміт YouTube"
    assert client.post("/api/error-guides/find", json={"text": "x"}).status_code == 401


def test_an_unknown_error_names_who_to_ask(client, make_user) -> None:
    make_user(role="superadmin")
    got = _find(client, make_user(), "щось зовсім нове 12345")
    assert got["guide"] is None and got["contact"]


def test_only_the_superadmin_edits_guides(client, make_user) -> None:
    for role in ("teacher", "admin"):
        hdr = make_user(role=role)
        assert client.get(ADMIN, headers=hdr).status_code == 403
        assert client.post(ADMIN, headers=hdr, json=_guide("abcdef")).status_code == 403
        assert client.put(f"{ADMIN}/1", headers=hdr, json=_guide("abcdef")).status_code == 403
        assert client.delete(f"{ADMIN}/1", headers=hdr).status_code == 403


def test_a_guide_added_in_the_admin_page_works_at_once(client, make_user) -> None:
    boss, t = make_user(role="superadmin"), make_user()
    r = client.post(ADMIN, headers=boss, json=_guide("дивна помилка"))
    assert r.status_code == 200, r.text
    gid = r.json()["guide"]["id"]
    try:
        assert _find(client, t, "Сталася ДИВНА\nпомилка 77")["guide"]["steps"] == ["Крок 1", "Крок 2"]
        # the more exact (longer) phrase wins, whatever the order
        exact = client.post(ADMIN, headers=boss, json=_guide("дивна помилка 77", "Точніша")).json()["guide"]["id"]
        assert _find(client, t, "дивна помилка 77")["guide"]["title"] == "Точніша"
        assert client.delete(f"{ADMIN}/{exact}", headers=boss).status_code == 200

        assert client.put(f"{ADMIN}/{gid}", headers=boss, json=_guide("інша фраза")).status_code == 200
        assert _find(client, t, "дивна помилка 77")["guide"] is None
        assert _find(client, t, "інша фраза")["guide"]["id"] == gid
    finally:
        assert client.delete(f"{ADMIN}/{gid}", headers=boss).status_code == 200
    assert client.delete(f"{ADMIN}/{gid}", headers=boss).status_code == 404


def test_bad_guides_are_refused(client, make_user) -> None:
    boss = make_user(role="superadmin")
    for body in (_guide("abc"), _guide("  "), {**_guide("abcdef"), "steps": [" "]}, {**_guide("abcdef"), "title": " "}):
        assert client.post(ADMIN, headers=boss, json=body).status_code == 400
    taken = client.post(ADMIN, headers=boss, json=_guide("sendpulse  (409)"))
    assert taken.status_code == 409 and "Урок зараз відкритий" in taken.json()["detail"]
