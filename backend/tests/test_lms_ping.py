from __future__ import annotations

from types import SimpleNamespace

import pytest
import requests

from app.services import lms_service
from app.services.lms_service import SendPulseLmsClient


@pytest.mark.parametrize("code,expected", [(200, True), (204, True), (404, True), (401, False), (403, False),
                                           (500, None), (502, None), (429, None)])
def test_ping_status_mapping(monkeypatch, code: int, expected) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(lms_service.requests, "get", lambda *a, **k: SimpleNamespace(status_code=code))
    ok, msg = SendPulseLmsClient("tok").ping_token("1", "2")
    assert ok is expected
    assert (msg == "") is (expected is True)


def test_ping_network_error_is_unknown(monkeypatch) -> None:
    def boom(*a, **k):  # type: ignore[no-untyped-def]
        raise requests.ConnectionError("dns")

    monkeypatch.setattr(lms_service.requests, "get", boom)
    ok, msg = SendPulseLmsClient("tok").ping_token()
    assert ok is None and msg


def test_unknown_ping_shows_yellow_not_green(client, make_user, monkeypatch) -> None:
    hdr = make_user()
    monkeypatch.setattr(lms_service.requests, "get", lambda *a, **k: SimpleNamespace(status_code=503))
    r = client.put("/api/lms/token", headers=hdr, json={"lms_token": "opaque-token", "verify_online": True})
    assert r.json()["color"] == "yellow"
    assert r.json()["status"] == "unknown"
