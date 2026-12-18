"""An LMS lesson is found by its date written in several ways, but always with the year."""
from __future__ import annotations

from datetime import date
from typing import Any, List

import pytest

from app.services.lms_service import SendPulseLmsClient, extract_lesson_topic, lesson_name_has_date

D = date(2026, 12, 17)


@pytest.mark.parametrize(
    "name",
    [
        "17.12.26 Будиночок Санти",
        "17.12.2026 Будиночок Санти",
        "Заняття 35. 17.12.26. Будиночок Санти",
        "17/12/26 Будиночок Санти",
        "17-12-2026 Будиночок Санти",
        "2026-12-17 Будиночок Санти",
        "17 грудня 2026 Будиночок Санти",
        "Будиночок Санти (17.12.2026)",
    ],
)
def test_date_with_year_is_found(name: str) -> None:
    assert lesson_name_has_date(name, D)


@pytest.mark.parametrize(
    "name",
    [
        "17.12 Будиночок Санти",  # no year: the course may have had a lesson on 17.12 last year
        "17 грудня Будиночок Санти",
        "17.12.25 Будиночок Санти",
        "17.12.2025 Будиночок Санти",
        "117.12.26 Будиночок",
        "18.12.26 Будиночок Санти",
        "Заняття 17. Будиночок Санти",
        "Вт+Чт 17.12.260",
    ],
)
def test_other_or_incomplete_dates_are_not(name: str) -> None:
    assert not lesson_name_has_date(name, D)


def test_lesson_from_last_year_is_not_taken() -> None:
    client = SendPulseLmsClient("x")
    lessons = [{"name": "17.12.2025 Торішній урок", "id": 1}, {"name": "17.12 Без року", "id": 2}, {"name": "17/12/2026 Цей", "id": 3}]
    client.get_lessons = lambda sid, cid, content=False: [{"lessons": lessons}]  # type: ignore[method-assign]
    assert client.get_lesson_by_name("s", "c", D)["id"] == 3
    client.get_lessons = lambda sid, cid, content=False: [{"lessons": lessons[:2]}]  # type: ignore[method-assign]
    assert client.get_lesson_by_name("s", "c", D) is None


def test_last_lesson_with_the_date_wins() -> None:
    client = SendPulseLmsClient("x")
    sections: List[Any] = [{"lessons": [{"name": "17.12.26 Частина 1", "id": 1}]}, {"lessons": [{"name": "17.12.2026 Частина 2", "id": 2}]}]
    client.get_lessons = lambda sid, cid, content=False: sections  # type: ignore[method-assign]
    assert client.get_lesson_by_name("s", "c", D)["id"] == 2


@pytest.mark.parametrize(
    "name,topic",
    [
        ("17/12/2026 Будиночок Санти", "Будиночок Санти"),
        ("2026-12-17 Будиночок Санти", "Будиночок Санти"),
        ("17 грудня 2026 Будиночок Санти", "Будиночок Санти"),
        ("17.12.26 Будиночок Санти", "Будиночок Санти"),
    ],
)
def test_topic_without_the_date(name: str, topic: str) -> None:
    assert extract_lesson_topic(name) == topic
