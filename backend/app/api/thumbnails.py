from __future__ import annotations

from typing import Any, Dict, List, Optional

import jwt
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.entities import Thumbnail, User
from app.services.thumbnail_service import (
    delete_user_thumbnail,
    get_thumbnail_file_path,
    process_and_store_thumbnail,
)

router = APIRouter(prefix="/api/thumbnails", tags=["thumbnails"])


class ShareThumbnailRequest(BaseModel):
    is_shared: bool


def serialize_thumbnail(t: Thumbnail, current_user_id: int) -> Dict[str, Any]:
    return {
        "id": t.id,
        "name": t.name,
        "mime_type": t.mime_type,
        "size_bytes": t.size_bytes,
        "width": t.width,
        "height": t.height,
        "was_compressed": t.was_compressed,
        "is_shared": bool(t.is_shared),
        "is_owner": t.user_id == current_user_id,
        "owner_name": t.user.name if t.user else "",
        "created_at": t.created_at.isoformat() if t.created_at else None,
    }


@router.get("")
def list_thumbnails(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    items = (
        db.query(Thumbnail)
        .filter(or_(Thumbnail.user_id == user.id, Thumbnail.is_shared.is_(True)))
        .order_by(Thumbnail.name.asc())
        .all()
    )
    return {"thumbnails": [serialize_thumbnail(t, user.id) for t in items]}


@router.post("")
async def upload_thumbnails(
    files: List[UploadFile] = File(...),
    is_shared: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    saved: List[Dict[str, Any]] = []
    errors: List[str] = []

    for f in files:
        raw = await f.read()
        try:
            thumb = process_and_store_thumbnail(db, user, f.filename or "thumbnail.jpg", raw)
            if is_shared and not thumb.is_shared:
                thumb.is_shared = True
                db.commit()
                db.refresh(thumb)
            saved.append(serialize_thumbnail(thumb, user.id))
        except ValueError as exc:
            errors.append(f"{f.filename}: {exc}")

    if not saved and errors:
        raise HTTPException(status_code=400, detail="; ".join(errors))

    return {"uploaded": saved, "errors": errors}


@router.patch("/{thumb_id}/share")
def toggle_thumbnail_share(
    thumb_id: int,
    req: ShareThumbnailRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    thumb = db.query(Thumbnail).filter(Thumbnail.id == thumb_id).first()
    if not thumb:
        raise HTTPException(status_code=404, detail="Обкладинку не знайдено")
    if thumb.user_id != user.id and user.role not in ("admin", "superadmin"):
        raise HTTPException(status_code=403, detail="Ви можете змінювати доступ лише до власних обкладинок")
    thumb.is_shared = req.is_shared
    db.commit()
    db.refresh(thumb)
    return {"thumbnail": serialize_thumbnail(thumb, user.id)}


@router.get("/{thumb_id}/image")
def serve_thumbnail_image(
    thumb_id: int,
    token: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> FileResponse:
    """
    Serves the teacher's private or shared thumbnail image (supports JWT via ?token=... for <img> tags).
    """
    if not token:
        raise HTTPException(status_code=401, detail="Необхідний токен доступу")
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
        user_id = int(payload["sub"])
    except Exception:
        raise HTTPException(status_code=401, detail="Недійсний токен")

    thumb = (
        db.query(Thumbnail)
        .filter(
            Thumbnail.id == thumb_id,
            or_(Thumbnail.user_id == user_id, Thumbnail.is_shared.is_(True)),
        )
        .first()
    )
    if not thumb:
        raise HTTPException(status_code=404, detail="Обкладинку не знайдено")

    path = get_thumbnail_file_path(thumb.user_id, thumb)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Файл обкладинки відсутній на диску")

    return FileResponse(str(path), media_type=thumb.mime_type)


@router.delete("/{thumb_id}")
def delete_thumbnail(
    thumb_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    ok = delete_user_thumbnail(db, user, thumb_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Обкладинку не знайдено")
    return {"deleted": True}
