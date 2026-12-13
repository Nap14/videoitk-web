"""Features that are not open to everyone: the superadmin turns them on per account in «Керування»."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

from app.models.entities import User

CALENDAR = "calendar"
GRADEBOOK = "gradebook"
GRADEBOOK_AUTOFILL = "gradebook_autofill"


@dataclass(frozen=True)
class Feature:
    key: str
    label: str
    description: str
    requires: Optional[str] = None  # works only together with this feature


FEATURES: Dict[str, Feature] = {
    f.key: f
    for f in (
        Feature(CALENDAR, "Google Calendar", "Синхронізація розкладу з календарем і разові переноси уроків"),
        Feature(GRADEBOOK, "Журнал оцінок", "Оцінки, присутність і теми в Google Таблиці викладача"),
        Feature(
            GRADEBOOK_AUTOFILL, "Авторозставляння", "Пропонує оцінки одразу за кілька занять", requires=GRADEBOOK
        ),
    )
}


def feature_enabled(user: User, key: str) -> bool:
    """The superadmin has every feature: this is the account that tries them first."""
    if user.role == "superadmin":
        return True
    parent = FEATURES[key].requires
    if parent and not feature_enabled(user, parent):
        return False
    return any(f.feature == key for f in user.features)
