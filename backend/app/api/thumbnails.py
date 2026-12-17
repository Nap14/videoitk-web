from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    THUMBNAIL_LINK_TTL_SECONDS,
    create_purpose_token,
    decode_purpose_token,
    get_current_user,
    is_admin,
)
from app.models.entities import Thumbnail, User
from app.services.cover_admin_service import used_by_others
from app.services.thumbnail_service import (
    delete_user_thumbnail,
    get_thumbnail_file_path,
    process_and_store_thumbnail,
)

router = APIRouter(prefix="/api/thumbnails", tags=["thumbnails"])


class ShareThumbnailRequest(BaseModel):
    is_shared: bool


def thumbnail_image_url(t: Thumbnail) -> str:
    """
    Short-lived link that grants access to THIS image only (not the user's session), so it can sit in
    an <img src> without leaking the login token into logs/history. `v` changes when the file is
    replaced, which busts the browser cache.
    """
    sig = create_purpose_token("thumb", {"tid": t.id}, THUMBNAIL_LINK_TTL_SECONDS)
    v = hashlib.sha1(t.storage_filename.encode("utf-8")).hexdigest()[:10]  # noqa: S324 (cache-buster, not security)
    return f"/api/thumbnails/{t.id}/image?v={v}&sig={sig}"


def serialize_thumbnail(t: Thumbnail, current_user_id: int) -> Dict[str, Any]:
    return {
        "image_url": thumbnail_image_url(t),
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


def _require_not_used_by_others(db: Session, thumb: Thumbnail, action: str) -> None:
    """Without the cover the other teachers' lessons would silently lose their image."""
    others = used_by_others(db, thumb)
    if others:
        raise HTTPException(
            status_code=409,
            detail=f"Не можна {action}: обкладинку «{thumb.name}» використовують інші викладачі ({others}). "
            "Адміністратор може замінити її іншою.",
        )


@router.get("", summary="My covers and the shared ones")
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


@router.post(
    "",
    summary="Upload covers",
    description="Up to 20 MB each, compressed to YouTube's limit. Files that failed are listed in `errors`.",
)
def upload_thumbnails(
    files: List[UploadFile] = File(...),
    is_shared: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    saved: List[Dict[str, Any]] = []
    errors: List[str] = []

    limit = settings.MAX_THUMBNAIL_UPLOAD_BYTES
    for f in files:
        raw = f.file.read(limit + 1)
        if len(raw) > limit:
            errors.append(f"{f.filename}: файл більший за {limit // (1024 * 1024)} МБ")
            continue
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


@router.patch(
    "/{thumb_id}/share",
    summary="Share a cover or make it private",
    description="Someone else's cover can be changed only by an admin.",
)
def toggle_thumbnail_share(
    thumb_id: int,
    req: ShareThumbnailRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    thumb = db.query(Thumbnail).filter(Thumbnail.id == thumb_id).first()
    if not thumb:
        raise HTTPException(status_code=404, detail="Обкладинку не знайдено")
    if thumb.user_id != user.id and not is_admin(user):
        raise HTTPException(status_code=403, detail="Ви можете змінювати доступ лише до власних обкладинок")
    if not req.is_shared:
        _require_not_used_by_others(db, thumb, "зробити приватною")
    thumb.is_shared = req.is_shared
    db.commit()
    db.refresh(thumb)
    return {"thumbnail": serialize_thumbnail(thumb, user.id)}


@router.get(
    "/{thumb_id}/image",
    summary="Cover image",
    description="Opened by the signed `image_url` from the list of covers, without a token.",
)
def serve_thumbnail_image(
    thumb_id: int,
    sig: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> FileResponse:
    """Serves an image via the signed link produced by `thumbnail_image_url` (see /api/thumbnails)."""
    payload = decode_purpose_token(sig or "", "thumb")
    if not payload or payload.get("tid") != thumb_id:
        raise HTTPException(status_code=401, detail="Посилання на обкладинку недійсне або прострочене")

    thumb = db.query(Thumbnail).filter(Thumbnail.id == thumb_id).first()
    if not thumb:
        raise HTTPException(status_code=404, detail="Обкладинку не знайдено")

    path = get_thumbnail_file_path(thumb.user_id, thumb)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Файл обкладинки відсутній на диску")

    return FileResponse(
        str(path),
        media_type=thumb.mime_type,
        headers={"Cache-Control": "private, max-age=3600", "Referrer-Policy": "no-referrer"},
    )


@router.delete(
    "/{thumb_id}",
    summary="Delete my cover",
    description="Not possible while other teachers use it.",
)
def delete_thumbnail(
    thumb_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    thumb = db.query(Thumbnail).filter(Thumbnail.id == thumb_id, Thumbnail.user_id == user.id).first()
    if thumb:
        _require_not_used_by_others(db, thumb, "видалити")
    ok = delete_user_thumbnail(db, user, thumb_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Обкладинку не знайдено")
    return {"deleted": True}
