"""«Керування» → «Обкладинки»: every teacher's covers, for admins and the superadmin."""
from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.thumbnails import thumbnail_image_url
from app.core.database import get_db
from app.core.security import require_admin
from app.models.entities import User
from app.services.cover_admin_service import (
    CoverInUseError,
    CoverNotFoundError,
    all_covers,
    copies,
    cover_usage,
    delete_unused_covers,
    merge_covers,
)

router = APIRouter(prefix="/api/admin/covers", tags=["admin"])

NOT_FOUND = "Якоїсь з обкладинок уже немає. Оновіть список."


@router.get(
    "",
    summary="Covers of every teacher",
    description="`used_by`: who uses it; `copy_group`: identical images.",
)
def list_covers(_: User = Depends(require_admin), db: Session = Depends(get_db)) -> Dict[str, Any]:
    covers = all_covers(db)
    usage = cover_usage(db)
    copy_of = copies(covers)
    names = {uid: name for uid, name in db.execute(select(User.id, User.name))}
    return {
        "covers": [
            {
                "id": c.id,
                "name": c.name,
                "image_url": thumbnail_image_url(c),
                "size_bytes": c.size_bytes,
                "width": c.width,
                "height": c.height,
                "is_shared": bool(c.is_shared),
                "owner_name": c.user.name,
                "used_by": sorted(names.get(uid, "") for uid in usage.get(c.id, {})),
                "copy_group": copy_of.get(c.id),
            }
            for c in covers
        ]
    }


class MergeCovers(BaseModel):
    keep_id: int
    remove_ids: List[int] = Field(..., min_length=1, max_length=200)


@router.post(
    "/merge",
    summary="Join copies into one cover",
    description="Everyone who used `remove_ids` is moved to `keep_id`.",
)
def merge(req: MergeCovers, _: User = Depends(require_admin), db: Session = Depends(get_db)) -> Dict[str, Any]:
    if set(req.remove_ids) <= {req.keep_id}:
        raise HTTPException(status_code=400, detail="Оберіть щонайменше дві обкладинки")
    try:
        return {"freed_bytes": merge_covers(db, req.keep_id, req.remove_ids)}
    except CoverNotFoundError as exc:
        raise HTTPException(status_code=404, detail=NOT_FOUND) from exc


class DeleteCovers(BaseModel):
    ids: List[int] = Field(..., min_length=1, max_length=200)


@router.post(
    "/delete",
    summary="Delete covers nobody uses",
    description="If any of them is in use, the answer is 409.",
)
def delete(req: DeleteCovers, _: User = Depends(require_admin), db: Session = Depends(get_db)) -> Dict[str, Any]:
    try:
        return {"freed_bytes": delete_unused_covers(db, req.ids)}
    except CoverNotFoundError as exc:
        raise HTTPException(status_code=404, detail=NOT_FOUND) from exc
    except CoverInUseError as exc:
        listed = ", ".join(f"«{c.name}»" for c in exc.covers[:5])
        raise HTTPException(
            status_code=409, detail=f"Цими обкладинками користуються: {listed}. Їх можна лише об'єднати з іншою."
        ) from exc
