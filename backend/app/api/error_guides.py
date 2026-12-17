"""What to do about an error: a teacher asks by the error's text, the superadmin edits the guides."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, require_superadmin
from app.models.entities import ErrorGuide, User
from app.services.error_guide_service import all_guides, find_guide, normalize, serialize_guide

router = APIRouter(tags=["error-guides"])

MIN_PHRASE = 5  # a shorter one would fit almost any error


class FindRequest(BaseModel):
    text: str = Field(..., max_length=2000)


@router.post(
    "/api/error-guides/find",
    summary="Find a guide by the error's text",
    description=(
        "If several fit, the one with the longest matching phrase wins. `contact`: who to ask when there is "
        "no guide."
    ),
)
def find(req: FindRequest, _: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Dict[str, Any]:
    guide = find_guide(all_guides(db), req.text)
    contact = db.query(User.name).filter(User.role == "superadmin").order_by(User.id).first()
    return {"guide": serialize_guide(guide) if guide else None, "contact": contact[0] if contact else None}


class GuideInput(BaseModel):
    title: str = Field(..., max_length=120)
    phrases: List[str] = Field(..., max_length=20)
    steps: List[str] = Field(..., max_length=20)

    @field_validator("phrases", "steps")
    @classmethod
    def _one_line_each(cls, lines: List[str]) -> List[str]:
        return [line for line in (" ".join(x.split()) for x in lines) if line]


def _check(req: GuideInput, db: Session, own_id: Optional[int] = None) -> Dict[str, str]:
    title = req.title.strip()
    if not title or not req.phrases or not req.steps:
        raise HTTPException(status_code=400, detail="Заповніть назву, фразу з помилки і хоча б один крок")
    if any(len(x) > 500 for x in req.phrases + req.steps):
        raise HTTPException(status_code=400, detail="Один рядок може мати до 500 символів")
    short = next((p for p in req.phrases if len(p) < MIN_PHRASE), None)
    if short:
        raise HTTPException(
            status_code=400, detail=f"Фраза «{short}» закоротка: потрібно щонайменше {MIN_PHRASE} символів"
        )
    wanted = {normalize(p) for p in req.phrases}
    for other in all_guides(db):
        if other.id != own_id and wanted & {normalize(p) for p in other.phrases.splitlines()}:
            raise HTTPException(status_code=409, detail=f"Така фраза вже є в інструкції «{other.title}»")
    return {"title": title, "phrases": "\n".join(req.phrases), "steps": "\n".join(req.steps)}


def _get(db: Session, guide_id: int) -> ErrorGuide:
    guide = db.get(ErrorGuide, guide_id)
    if guide is None:
        raise HTTPException(status_code=404, detail="Інструкцію не знайдено")
    return guide


@router.get("/api/admin/error-guides", summary="All guides")
def list_guides(_: User = Depends(require_superadmin), db: Session = Depends(get_db)) -> Dict[str, Any]:
    return {"guides": [serialize_guide(g) for g in all_guides(db)]}


@router.post(
    "/api/admin/error-guides",
    summary="Add a guide",
    description=(
        "`phrases`: parts of the error's text, from 5 characters; `steps`: what to do, one step per item."
    ),
)
def create_guide(
    req: GuideInput, _: User = Depends(require_superadmin), db: Session = Depends(get_db)
) -> Dict[str, Any]:
    guide = ErrorGuide(**_check(req, db))
    db.add(guide)
    db.commit()
    return {"guide": serialize_guide(guide)}


@router.put("/api/admin/error-guides/{guide_id}", summary="Change a guide")
def update_guide(
    guide_id: int, req: GuideInput, _: User = Depends(require_superadmin), db: Session = Depends(get_db)
) -> Dict[str, Any]:
    guide = _get(db, guide_id)
    for field, value in _check(req, db, own_id=guide_id).items():
        setattr(guide, field, value)
    db.commit()
    return {"guide": serialize_guide(guide)}


@router.delete("/api/admin/error-guides/{guide_id}", summary="Delete a guide")
def delete_guide(
    guide_id: int, _: User = Depends(require_superadmin), db: Session = Depends(get_db)
) -> Dict[str, Any]:
    db.delete(_get(db, guide_id))
    db.commit()
    return {"deleted": True}
