from __future__ import annotations

import base64
import hashlib
import json
from urllib.parse import parse_qs, urlparse

import pytest
import requests
from google_auth_oauthlib.flow import Flow

from app.core.security import decode_purpose_token
from app.services import google_calendar_service, youtube_service
from app.services.google_oauth import MissingScopeError, fetch_credentials, pkce_verifier_from_state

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
    url = youtube_service.build_oauth_authorization_url("https://example.test/cb", "state", code_verifier="v" * 50)
    qs = parse_qs(urlparse(url).query)
    assert "include_granted_scopes" not in qs
    assert qs["scope"] == [YT]


@pytest.mark.parametrize(
    "prefix,purpose,exchange_mod,exchange_fn",
    [
        ("/api/youtube", "oauth_state", "app.api.youtube", "exchange_oauth_code"),
        ("/api/calendar", "calendar_oauth_state", "app.api.calendar", "exchange_calendar_oauth_code"),
    ],
)
def test_pkce_verifier_survives_from_start_to_callback(
    client, make_user, monkeypatch, prefix, purpose, exchange_mod, exchange_fn
) -> None:
    """Google demands the PKCE code_verifier at the exchange ("Missing code verifier" otherwise)."""
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "csecret")
    hdr = make_user(role="superadmin")  # the calendar flow is behind the superadmin-only feature flag

    start = client.get(f"{prefix}/oauth/start", headers=hdr).json()
    qs = parse_qs(urlparse(start["auth_url"]).query)
    state = qs["state"][0]
    payload = decode_purpose_token(state, purpose)
    verifier = pkce_verifier_from_state(payload)
    assert verifier and verifier not in state  # carried encrypted, never in clear text
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    assert qs["code_challenge"] == [challenge] and qs["code_challenge_method"] == ["S256"]

    seen = {}
    monkeypatch.setattr(
        f"{exchange_mod}.{exchange_fn}",
        lambda db, user, code, redirect_uri, code_verifier: seen.update(code_verifier=code_verifier),
    )
    r = client.get(f"{prefix}/oauth/callback", params={"state": state, "code": "abc"}, follow_redirects=False)
    assert r.status_code in (302, 307)
    assert seen["code_verifier"] == verifier


def test_exchange_sends_code_verifier_to_google(monkeypatch) -> None:
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "csecret")
    sent = {}

    def fake_fetch(flow, code, required):  # type: ignore[no-untyped-def]
        sent["verifier"] = flow.code_verifier
        raise MissingScopeError("stop here")

    monkeypatch.setattr(google_calendar_service, "fetch_credentials", fake_fetch)
    with pytest.raises(MissingScopeError):
        google_calendar_service.exchange_calendar_oauth_code(
            None, None, code="c", redirect_uri="https://example.test/cb", code_verifier="x" * 60  # type: ignore[arg-type]
        )
    assert sent["verifier"] == "x" * 60
