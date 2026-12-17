"""Which guide fits an error: the one whose phrase occurs in the error's text (the longest phrase wins)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.models.entities import ErrorGuide


def normalize(text: str) -> str:
    return " ".join((text or "").casefold().split())


def all_guides(db: Session) -> List[ErrorGuide]:
    return db.query(ErrorGuide).order_by(ErrorGuide.id).all()


def find_guide(guides: List[ErrorGuide], error_text: str) -> Optional[ErrorGuide]:
    text = normalize(error_text)
    best: Optional[ErrorGuide] = None
    best_length = 0
    for guide in guides:
        for phrase in map(normalize, guide.phrases.splitlines()):
            if len(phrase) > best_length and phrase in text:
                best, best_length = guide, len(phrase)
    return best


def serialize_guide(g: ErrorGuide) -> Dict[str, Any]:
    return {"id": g.id, "title": g.title, "phrases": g.phrases.splitlines(), "steps": g.steps.splitlines()}
