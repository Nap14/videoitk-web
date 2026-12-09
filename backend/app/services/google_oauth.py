"""Shared helpers for the Google OAuth code exchange (YouTube and Google Calendar use one OAuth client)."""
from __future__ import annotations

import secrets
from typing import Any, Dict, Iterable, Mapping, Set

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow

from app.core.secret_store import decrypt_str, encrypt_str


class MissingScopeError(ValueError):
    """The user unticked the permission we asked for on Google's consent screen."""


def pkce_state_fields() -> tuple[str, Dict[str, str]]:
    """
    PKCE: a fresh code_verifier for one login. google-auth-oauthlib sends its hash with the authorization
    URL, and Google then demands the verifier itself at the code exchange, which runs in another request.
    We carry it inside the signed `state` token, encrypted so it is never visible in URLs or browser history.
    Returns (verifier, extra state payload).
    """
    verifier = secrets.token_urlsafe(64)  # ~86 chars; RFC 7636 allows 43-128
    return verifier, {"cv": encrypt_str(verifier)}


def pkce_verifier_from_state(payload: Mapping[str, Any]) -> str:
    return decrypt_str(str(payload.get("cv") or ""))


def granted_scopes(token: Mapping[str, Any]) -> Set[str]:
    scope = token.get("scope")
    if isinstance(scope, str):
        return set(scope.split())
    if isinstance(scope, (list, tuple, set)):
        return {str(s) for s in scope}
    return set()


def fetch_credentials(flow: Flow, code: str, required_scopes: Iterable[str]) -> Credentials:
    """
    Exchanges the authorization code and checks that every required scope was really granted.

    Google may return MORE scopes than requested (other scopes this user already granted to the same
    OAuth client) or FEWER (granular consent: the user unticked a checkbox). oauthlib treats any
    difference as an error ("Scope has changed"); we accept the token Google issued for this one exchange
    and decide ourselves: extra scopes are fine, a missing required scope is a MissingScopeError.
    """
    required = list(required_scopes)
    try:
        flow.fetch_token(code=code)
    except Warning as w:  # oauthlib raises a bare Warning carrying the issued token
        token = getattr(w, "token", None)
        if token is None:
            raise
        flow.oauth2session.token = token

    token = flow.oauth2session.token or {}
    # RFC 6749 §5.1: no "scope" in the response means exactly the requested scopes were granted
    got = granted_scopes(token) or set(required)
    missing = [s for s in required if s not in got]
    if missing:
        raise MissingScopeError("Не надано потрібний доступ: " + ", ".join(missing))
    return flow.credentials
