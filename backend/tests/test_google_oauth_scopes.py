from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse

import pytest
import requests
from google_auth_oauthlib.flow import Flow

from app.services import youtube_service
from app.services.google_oauth import MissingScopeError, fetch_credentials

YT = "https://www.googleapis.com/auth/youtube"
CAL = "https://www.googleapis.com/auth/calendar.readonly"
CLIENT = {
    "web": {
        "client_id": "cid",
        "client_secret": "csecret",
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "redirect_uris": ["https://example.test/cb"],
    }
}


def _flow_with_google_reply(monkeypatch, requested: list[str], granted_scope: str | None) -> Flow:
    """A real Flow whose token endpoint answers like Google, granting `granted_scope`."""
    flow = Flow.from_client_config(CLIENT, scopes=requested)
    flow.redirect_uri = "https://example.test/cb"
    body = {"access_token": "at", "refresh_token": "rt", "token_type": "Bearer", "expires_in": 3599}
    if granted_scope is not None:
        body["scope"] = granted_scope

    def fake_request(method, url, **kwargs):  # type: ignore[no-untyped-def]
        r = requests.Response()
        r.status_code = 200
        r._content = json.dumps(body).encode()
        r.headers["Content-Type"] = "application/json"
        r.url = url
        r.request = requests.Request(method, url).prepare()
        return r

    monkeypatch.setattr(flow.oauth2session, "request", fake_request)
    return flow


def test_extra_scope_already_granted_to_the_client_is_accepted(monkeypatch) -> None:
    # The same Google account connected Calendar earlier; the YouTube exchange returns both scopes
    flow = _flow_with_google_reply(monkeypatch, [YT], f"{YT} {CAL}")
    creds = fetch_credentials(flow, "code", [YT])
    assert creds.token == "at"
    assert creds.refresh_token == "rt"


def test_same_scope_and_omitted_scope_are_accepted(monkeypatch) -> None:
    assert fetch_credentials(_flow_with_google_reply(monkeypatch, [CAL], CAL), "c", [CAL]).token == "at"
    assert fetch_credentials(_flow_with_google_reply(monkeypatch, [CAL], None), "c", [CAL]).token == "at"


def test_unticked_required_scope_is_rejected(monkeypatch) -> None:
    # Granular consent: the user left only the basic profile scope
    flow = _flow_with_google_reply(monkeypatch, [YT], "openid")
    with pytest.raises(MissingScopeError):
        fetch_credentials(flow, "code", [YT])


def test_youtube_auth_url_does_not_merge_previously_granted_scopes(monkeypatch) -> None:
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "csecret")
    url = youtube_service.build_oauth_authorization_url("https://example.test/cb", "state")
    qs = parse_qs(urlparse(url).query)
    assert "include_granted_scopes" not in qs
    assert qs["scope"] == [YT]
