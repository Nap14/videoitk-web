"""The course playlist is found even when the course is written a bit differently, and a fresh playlist gets the video."""
from __future__ import annotations

import json
from typing import Any, Dict, List

import httplib2
import pytest
from googleapiclient.errors import HttpError

from app.services.youtube_service import add_to_course_playlist, pick_course_playlist, split_course_part


def _pl(pid: str, title: str, count: int = 0) -> Dict[str, Any]:
    return {"id": pid, "snippet": {"title": title}, "contentDetails": {"itemCount": count}}


@pytest.mark.parametrize(
    "typed,course,suffix",
    [
        ("Петренко Олег/3Д інженер/Шевченко/2 частина", "Петренко Олег/3Д інженер/Шевченко", " Ч2"),
        ("3Д інженер Вт+Чт 18:00 Шевченко/ 1 частина", "3Д інженер Вт+Чт 18:00 Шевченко", " Ч1"),
        ("Roblox частина 3", "Roblox", " Ч3"),
        ("Roblox Ч2", "Roblox", " Ч2"),
        ("Unity part 2/", "Unity", " Ч2"),
        ("Blender Pro 2.0 — Вт/Чт 20:00", "Blender Pro 2.0 — Вт/Чт 20:00", ""),
        ("Python 1.0", "Python 1.0", ""),
        ("2 частина", "2 частина", ""),
    ],
)
def test_part_typed_into_the_course_goes_to_the_suffix(typed: str, course: str, suffix: str) -> None:
    assert split_course_part(typed) == (course, suffix)


def test_suffix_already_given_is_kept() -> None:
    assert split_course_part("Курс/2 частина", " Ч1") == ("Курс", " Ч1")


OLD = [
    _pl("old-pet", "Петренко Олег/ 3Д інженер/Шевченко Анна/", 22),
    _pl("old-kov", "Коваль Ірина 3Д інженер Шевченко А", 17),
    _pl("game", "Коваль Ірина/GameSpace/Шевченко А", 40),
    _pl("unity-tue", "Unity5 1.0 — Вт/Чт 19:00", 3),
    _pl("unity-wed", "Unity5 1.0 — Ср 19:00", 2),
]


@pytest.mark.parametrize(
    "course,pid",
    [
        ("Петренко Олег/3Д інженер/Шевченко", "old-pet"),
        ("Петренко Олег/3Д інженер/Шевченко/2 частина", "old-pet"),
        ("Коваль Ірина/3Д інженер/Шевченко", "old-kov"),
        ("Unity5 1.0 — Ср 19:00", "unity-wed"),
        ("unity5 1.0 —  ср 19:00/", "unity-wed"),
        ("Коваль Ірина/Python", None),
        ("Roblox", None),
    ],
)
def test_course_finds_its_playlist(course: str, pid: str) -> None:
    assert pick_course_playlist(OLD, course) == pid


def test_exact_title_wins_and_ties_go_to_the_bigger_playlist() -> None:
    lists = [_pl("a", "Курс Група Вчитель Анна", 9), _pl("b", "Курс Група Вчитель", 1), _pl("c", "Курс Група Вчитель", 5)]
    assert pick_course_playlist(lists, "Курс Група Вчитель") == "c"
    # one extra word each: the playlist with more videos
    assert pick_course_playlist(lists[:1] + [_pl("d", "Курс Група Вчитель М", 2)], "Курс Група Вчитель") == "a"
    # fewer extra words win
    assert pick_course_playlist([_pl("e", "Курс Група Вчитель Анна Іванівна", 50), _pl("f", "Курс Група Вчитель М", 1)], "Курс Група Вчитель") == "f"


def _already_exists() -> HttpError:
    body = {"error": {"code": 409, "message": "Requested entity already exists", "errors": [{"domain": "global", "reason": "alreadyExists"}]}}
    return HttpError(httplib2.Response({"status": 409}), json.dumps(body).encode())


class _Call:
    def __init__(self, fn: Any) -> None:
        self.fn = fn

    def execute(self) -> Any:
        return self.fn()


class FakeYouTube:
    def __init__(self, playlists: List[Dict[str, Any]], refusals: int = 0) -> None:
        self.playlists_ = playlists
        self.refusals = refusals
        self.inserted: List[tuple] = []
        self.created: List[str] = []

    def playlists(self) -> "FakeYouTube":
        return self

    def playlistItems(self) -> "FakeYouTube":
        return self

    def list(self, **_: Any) -> _Call:
        return _Call(lambda: {"items": self.playlists_})

    def list_next(self, *_: Any) -> None:
        return None

    def insert(self, part: str, body: Dict[str, Any]) -> _Call:
        if "status" in part:  # playlists().insert
            def create() -> Dict[str, Any]:
                self.created.append(body["snippet"]["title"])
                return {"id": "new"}
            return _Call(create)

        def add() -> Dict[str, Any]:
            if self.refusals:
                self.refusals -= 1
                raise _already_exists()
            self.inserted.append((body["snippet"]["playlistId"], body["snippet"]["resourceId"]["videoId"]))
            return {}
        return _Call(add)


def test_video_goes_to_the_old_playlist() -> None:
    yt = FakeYouTube(list(OLD))
    assert add_to_course_playlist(yt, "Петренко Олег/3Д інженер/Шевченко/2 частина", "v1", sleep=lambda _: None) == "old-pet"
    assert yt.inserted == [("old-pet", "v1")] and yt.created == []


def test_fresh_playlist_is_given_time() -> None:
    slept: List[float] = []
    yt = FakeYouTube([], refusals=2)
    assert add_to_course_playlist(yt, "Новий курс/Група/2 частина", "v2", sleep=slept.append) == "new"
    assert yt.created == ["Новий курс/Група"]
    assert yt.inserted == [("new", "v2")] and slept == [3, 8]


def test_old_playlist_refusal_is_not_retried() -> None:
    yt = FakeYouTube(list(OLD), refusals=1)
    with pytest.raises(HttpError):
        add_to_course_playlist(yt, "Unity5 1.0 — Ср 19:00", "v3", sleep=lambda _: pytest.fail("no wait"))
