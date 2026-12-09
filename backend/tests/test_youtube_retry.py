"""Playlist insert is retried on YouTube's temporary errors (409 SERVICE_UNAVAILABLE etc.), not on others."""
from __future__ import annotations

import json

import httplib2
import pytest
from googleapiclient.errors import HttpError

from app.services.youtube_service import execute_with_retry, is_transient_youtube_error


def _err(status: int, reason: str, message: str = "x") -> HttpError:
    body = {"error": {"code": status, "message": message, "errors": [{"domain": "youtube.CoreErrorDomain", "reason": reason}]}}
    return HttpError(httplib2.Response({"status": status}), json.dumps(body).encode())


class FakeRequest:
    def __init__(self, outcomes):  # type: ignore[no-untyped-def]
        self.outcomes = list(outcomes)
        self.calls = 0

    def execute(self):  # type: ignore[no-untyped-def]
        self.calls += 1
        out = self.outcomes.pop(0)
        if isinstance(out, Exception):
            raise out
        return out


def test_the_error_from_production_is_transient() -> None:
    assert is_transient_youtube_error(_err(409, "SERVICE_UNAVAILABLE", "The operation was aborted."))
    assert is_transient_youtube_error(_err(503, "backendError"))
    assert is_transient_youtube_error(_err(500, "internalError"))


@pytest.mark.parametrize("status,reason", [(403, "forbidden"), (404, "playlistNotFound"), (403, "quotaExceeded"), (409, "videoAlreadyInPlaylist")])
def test_permanent_errors_are_not_retried(status: int, reason: str) -> None:
    req = FakeRequest([_err(status, reason)])
    slept: list = []
    with pytest.raises(HttpError):
        execute_with_retry(req, sleep=slept.append)
    assert req.calls == 1 and slept == []


def test_succeeds_after_temporary_errors() -> None:
    req = FakeRequest([_err(409, "SERVICE_UNAVAILABLE"), _err(503, "backendError"), {"id": "item1"}])
    slept: list = []
    assert execute_with_retry(req, sleep=slept.append) == {"id": "item1"}
    assert req.calls == 3 and slept == [2, 5]


def test_gives_up_after_all_retries() -> None:
    req = FakeRequest([_err(409, "SERVICE_UNAVAILABLE")] * 4)
    slept: list = []
    with pytest.raises(HttpError):
        execute_with_retry(req, sleep=slept.append)
    assert req.calls == 4 and slept == [2, 5, 10]
