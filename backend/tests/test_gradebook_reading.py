"""How the gradebook is read from Google: few rows, few requests, no duplicate reads, no stale data on refresh."""
from __future__ import annotations

import threading
import time
from datetime import date
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest
from gradebook_fixtures import build_sheet

from app.services import google_sheets_service as gs

USER: Any = SimpleNamespace(id=1)
CREDS: Any = object()


def _long_sheet(title: str, students: int) -> Dict[str, Any]:
    sheet = build_sheet(title=title)
    rows = sheet["data"][0]["rowData"][:5]
    for i in range(students):
        rows.append({"values": [{}, {}, {"formattedValue": f"Учень {i + 1}"}]})
    rows += [{"values": []}, {"values": [{}, {}, {"formattedValue": "Учні 2025"}]}]
    sheet["data"][0]["rowData"] = rows
    return sheet


@pytest.fixture
def google(monkeypatch):  # type: ignore[no-untyped-def]
    state = SimpleNamespace(sheets={}, grid_calls=[], delay=0.0)

    def call(creds: Any, method: str, spreadsheet_id: str, suffix: str = "", params: Any = None, body: Any = None) -> Any:
        if not params.get("includeGridData"):
            tabs = [{"properties": {"sheetId": i, "title": t, "index": i}} for i, t in enumerate(state.sheets)]
            return {"properties": {"title": "Журнал"}, "sheets": tabs}
        ranges: List[str] = params["ranges"]
        state.grid_calls.append(ranges)
        time.sleep(state.delay)
        out = []
        for r in ranges:
            title, cells = r.rsplit("!", 1)
            n = int("".join(ch for ch in cells.split(":")[1] if ch.isdigit()))
            sheet = state.sheets[title.strip("'")]
            out.append({**sheet, "data": [{"rowData": sheet["data"][0]["rowData"][:n]}]})
        return {"sheets": out}

    monkeypatch.setattr(gs, "_sheets_call", call)
    monkeypatch.setattr(gs, "today_school", lambda: date(2026, 12, 11))
    gs._cache.clear()
    yield state
    gs._cache.clear()


# The header takes 5 rows, so with 14 students the empty row after them is the last of the first 20 rows
@pytest.mark.parametrize(("students", "requests"), [(0, 1), (14, 1), (15, 2), (16, 2), (30, 2)])
def test_a_long_list_of_students_is_never_cut(google, students: int, requests: int) -> None:
    google.sheets = {"A": _long_sheet("A", students)}
    tab = gs.get_parsed_tabs(USER, CREDS, "sid", ["A"])["A"]
    assert [s.name for s in tab.students] == [f"Учень {i + 1}" for i in range(students)]
    assert len(google.grid_calls) == requests


def test_only_the_long_tab_is_read_again(google) -> None:
    google.sheets = {"A": _long_sheet("A", 2), "B": _long_sheet("B", 25)}
    tabs = gs.get_parsed_tabs(USER, CREDS, "sid", ["A", "B"])
    assert (len(tabs["A"].students), len(tabs["B"].students)) == (2, 25)
    assert [len(c) for c in google.grid_calls] == [2, 1]


def test_simultaneous_requests_share_one_read(google) -> None:
    google.sheets = {"A": build_sheet(title="A")}
    google.delay = 0.1
    results: List[Any] = []
    threads = [
        threading.Thread(target=lambda: results.append(gs.get_parsed_tabs(USER, CREDS, "sid", ["A"]))) for _ in range(4)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(results) == 4 and all(len(r["A"].students) == 2 for r in results)
    assert len(google.grid_calls) == 1


def test_refresh_does_not_take_a_read_that_began_earlier(google) -> None:
    """Writes are checked against a refreshed tab, so it must not come from a read already under way."""
    google.sheets = {"A": build_sheet(title="A")}
    google.delay = 0.2
    first = threading.Thread(target=lambda: gs.get_parsed_tabs(USER, CREDS, "sid", ["A"]))
    first.start()
    while not google.grid_calls:
        time.sleep(0.005)
    gs.get_parsed_tabs(USER, CREDS, "sid", ["A"], refresh=True)
    first.join()
    assert len(google.grid_calls) == 2


def test_expired_tabs_leave_the_memory(google, monkeypatch) -> None:
    google.sheets = {"A": build_sheet(title="A"), "B": build_sheet(title="B")}
    gs.get_parsed_tabs(USER, CREDS, "sid", ["A"])
    now = time.monotonic()
    monkeypatch.setattr(gs.time_mod, "monotonic", lambda: now + gs.CACHE_TTL_SECONDS + 1)
    gs.get_parsed_tabs(USER, CREDS, "sid", ["B"])
    assert (1, "sid", "A") not in gs._cache and (1, "sid", "B") in gs._cache


class _Response:
    reason = "Error"

    def __init__(self, status: int, payload: Any):
        self.status_code, self.payload = status, payload

    def json(self) -> Any:
        if self.payload is None:
            raise ValueError("not json")
        return self.payload


@pytest.mark.parametrize(
    ("status", "payload", "shown_as"),
    [(403, {"error": {"message": "denied"}}, 400), (404, None, 400), (429, {"error": {"message": "quota"}}, 502), (500, [], 502)],
)
def test_google_errors_keep_their_status(monkeypatch, status: int, payload: Any, shown_as: int) -> None:
    from app.api.gradebook import _google_error

    monkeypatch.setattr(gs.AuthorizedSession, "request", lambda self, *a, **k: _Response(status, payload))
    from google.oauth2.credentials import Credentials

    with pytest.raises(gs.SheetsApiError) as err:
        gs._sheets_call(Credentials(token="t"), "GET", "sid")
    assert err.value.status == status
    assert _google_error(err.value).status_code == shown_as
