from __future__ import annotations

import io
import os
import re
import uuid
from pathlib import Path
from typing import Tuple

from PIL import Image
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.entities import ScheduleSlot, Thumbnail, User

YOUTUBE_MAX_THUMBNAIL_BYTES = 1_950_000  # Keep safely under YouTube's strict 2 MB (2,097,152 B) limit
MAX_DIMENSION = 1920


def sanitize_display_name(filename: str) -> str:
    base = os.path.basename(filename.strip())
    base = re.sub(r"[^\w.\- ()а-яА-ЯіїєґІЇЄҐ]", "_", base)
    return base or "thumbnail.jpg"


def process_and_store_thumbnail(
    db: Session,
    user: User,
    original_filename: str,
    raw_bytes: bytes,
) -> Thumbnail:
    if not raw_bytes:
        raise ValueError("Файл порожній")

    try:
        img = Image.open(io.BytesIO(raw_bytes))
        img.load()
    except Exception as exc:
        raise ValueError(f"Не вдалося відкрити зображення: {exc}")

    orig_format = (img.format or "JPEG").upper()
    width, height = img.size
    was_compressed = False

    final_bytes = raw_bytes
    mime_type = "image/png" if orig_format == "PNG" else "image/jpeg"
    ext = ".png" if orig_format == "PNG" else ".jpg"

    # Compress or resize if over YouTube's 2MB limit or unsupported format (e.g. WEBP/BMP/TIFF)
    if len(raw_bytes) > YOUTUBE_MAX_THUMBNAIL_BYTES or orig_format not in ("JPEG", "JPG", "PNG"):
        was_compressed = True
        if img.mode in ("RGBA", "LA", "P"):
            bg = Image.new("RGB", img.size, (255, 255, 255))
            rgba = img.convert("RGBA")
            bg.paste(rgba, mask=rgba.split()[3])
            img = bg
        elif img.mode != "RGB":
            img = img.convert("RGB")

        if max(img.size) > MAX_DIMENSION:
            img.thumbnail((MAX_DIMENSION, MAX_DIMENSION), Image.Resampling.LANCZOS)
            width, height = img.size

        for quality in (92, 86, 80, 72, 65):
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality, optimize=True)
            candidate = buf.getvalue()
            if len(candidate) <= YOUTUBE_MAX_THUMBNAIL_BYTES or quality == 65:
                final_bytes = candidate
                mime_type = "image/jpeg"
                ext = ".jpg"
                break

    display_name = sanitize_display_name(original_filename)
    user_dir = settings.user_thumbnails_dir(user.id)
    storage_filename = f"{uuid.uuid4().hex}{ext}"
    full_path = user_dir / storage_filename
    full_path.write_bytes(final_bytes)

    # Replace existing thumbnail with same display name for this teacher, if present
    existing = (
        db.query(Thumbnail)
        .filter(Thumbnail.user_id == user.id, Thumbnail.name == display_name)
        .first()
    )
    if existing:
        old_path = user_dir / existing.storage_filename
        if old_path.exists():
            try:
                old_path.unlink()
            except OSError:
                pass
        existing.storage_filename = storage_filename
        existing.mime_type = mime_type
        existing.size_bytes = len(final_bytes)
        existing.width = width
        existing.height = height
        existing.was_compressed = was_compressed
        thumb = existing
    else:
        thumb = Thumbnail(
            user_id=user.id,
            name=display_name,
            storage_filename=storage_filename,
            mime_type=mime_type,
            size_bytes=len(final_bytes),
            width=width,
            height=height,
            was_compressed=was_compressed,
        )
        db.add(thumb)

    db.flush()

    # Auto-link any schedule slots of this teacher that had this filename as a hint!
    stem_lower = Path(display_name).stem.lower()
    slots = db.query(ScheduleSlot).filter(ScheduleSlot.user_id == user.id).all()
    for slot in slots:
        if slot.thumbnail_id is None and slot.thumbnail_name_hint:
            hint = os.path.basename(slot.thumbnail_name_hint).strip()
            if hint.lower() == display_name.lower() or Path(hint).stem.lower() == stem_lower:
                slot.thumbnail_id = thumb.id

    db.commit()
    db.refresh(thumb)
    return thumb


def get_thumbnail_file_path(user_id: int, thumb: Thumbnail) -> Path:
    return settings.user_thumbnails_dir(user_id) / thumb.storage_filename


def delete_user_thumbnail(db: Session, user: User, thumb_id: int) -> bool:
    thumb = (
        db.query(Thumbnail)
        .filter(Thumbnail.id == thumb_id, Thumbnail.user_id == user.id)
        .first()
    )
    if not thumb:
        return False

    path = get_thumbnail_file_path(user.id, thumb)
    if path.exists():
        try:
            path.unlink()
        except OSError:
            pass

    db.delete(thumb)
    db.commit()
    return True
