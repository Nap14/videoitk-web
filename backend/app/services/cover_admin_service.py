"""Covers of the whole school: who uses them, joining copies, deleting the ones nobody uses.

A cover is in use when a weekly lesson or a saved calendar title points to it, or a video is being uploaded
with it right now. Finished uploads do not count: YouTube already has its own copy of the image.
"""
from __future__ import annotations

import hashlib
import logging
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, joinedload

from app.models.entities import CourseAlias, ScheduleSlot, Thumbnail, UploadRecord
from app.services.thumbnail_service import get_thumbnail_file_path

logger = logging.getLogger("videoitk.covers")

# an upload session that is older was abandoned
UPLOAD_IN_PROGRESS = timedelta(days=1)


class CoverInUseError(Exception):
    def __init__(self, covers: List[Thumbnail]) -> None:
        super().__init__("cover in use")
        self.covers = covers


class CoverNotFoundError(Exception):
    pass


def cover_usage(db: Session, cover_ids: Optional[Sequence[int]] = None) -> Dict[int, Dict[int, int]]:
    """{cover id: {user id: number of places}}; covers that nobody uses are left out."""
    sources = [
        select(model.thumbnail_id, model.user_id, func.count(model.id))
        .where(model.thumbnail_id.is_not(None))
        .group_by(model.thumbnail_id, model.user_id)
        for model in (ScheduleSlot, CourseAlias)
    ]
    sources.append(
        select(UploadRecord.thumbnail_id, UploadRecord.user_id, func.count(UploadRecord.id))
        .where(
            UploadRecord.thumbnail_id.is_not(None),
            UploadRecord.youtube_status == "uploading",
            UploadRecord.created_at >= datetime.now(timezone.utc) - UPLOAD_IN_PROGRESS,
        )
        .group_by(UploadRecord.thumbnail_id, UploadRecord.user_id)
    )
    out: Dict[int, Dict[int, int]] = defaultdict(lambda: defaultdict(int))
    wanted = None if cover_ids is None else set(cover_ids)
    for query in sources:
        for cover_id, user_id, count in db.execute(query):
            if wanted is None or cover_id in wanted:
                out[cover_id][user_id] += count
    return {cover_id: dict(users) for cover_id, users in out.items()}


def used_by_others(db: Session, cover: Thumbnail) -> int:
    """How many teachers other than the owner use this cover."""
    return sum(1 for user_id in cover_usage(db, [cover.id]).get(cover.id, {}) if user_id != cover.user_id)


def all_covers(db: Session) -> List[Thumbnail]:
    query = select(Thumbnail).options(joinedload(Thumbnail.user)).order_by(func.lower(Thumbnail.name), Thumbnail.id)
    return list(db.scalars(query))


def copies(covers: Sequence[Thumbnail]) -> Dict[int, int]:
    """{cover id: the smallest id among its exact copies}, only for covers that have copies.

    Identical files have the same size, so only those are read from the disk.
    """
    by_size: Dict[int, List[Thumbnail]] = defaultdict(list)
    for c in covers:
        by_size[c.size_bytes].append(c)
    by_content: Dict[str, List[int]] = defaultdict(list)
    for same_size in by_size.values():
        if len(same_size) < 2:
            continue
        for c in same_size:
            try:
                digest = hashlib.sha256(get_thumbnail_file_path(c.user_id, c).read_bytes()).hexdigest()
            except OSError:  # the file is gone: nothing to compare
                continue
            by_content[digest].append(c.id)
    return {cid: min(ids) for ids in by_content.values() if len(ids) > 1 for cid in ids}


def _load(db: Session, ids: Set[int]) -> List[Thumbnail]:
    covers = list(db.scalars(select(Thumbnail).where(Thumbnail.id.in_(ids)).order_by(Thumbnail.id)))
    if len(covers) != len(ids):
        raise CoverNotFoundError
    return covers


def _delete(db: Session, covers: Sequence[Thumbnail]) -> int:
    """Removes the rows and commits; the files go only after that, so a failed commit loses nothing."""
    files: List[Path] = [get_thumbnail_file_path(c.user_id, c) for c in covers]
    freed = sum(c.size_bytes for c in covers)
    for c in covers:
        db.delete(c)
    db.commit()
    for path in files:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.exception("Cover file was not deleted")
    return freed


def merge_covers(db: Session, keep_id: int, remove_ids: Sequence[int]) -> int:
    """Every lesson, calendar title and upload moves to `keep_id`, the other covers are deleted. Returns freed bytes."""
    remove = set(remove_ids) - {keep_id}
    covers = _load(db, remove | {keep_id})
    keeper = next(c for c in covers if c.id == keep_id)
    losers = [c for c in covers if c.id != keep_id]

    for model in (ScheduleSlot, CourseAlias, UploadRecord):
        values = {"thumbnail_id": keep_id}
        if hasattr(model, "updated_at"):
            # the teacher changed nothing: without this the statistics would show a fresh LMS sync
            values["updated_at"] = model.updated_at
        db.execute(
            update(model).where(model.thumbnail_id.in_(remove)).values(**values).execution_options(synchronize_session=False)
        )
    # a private cover works only for its owner
    if any(c.is_shared or c.user_id != keeper.user_id for c in losers) or used_by_others(db, keeper):
        keeper.is_shared = True
    db.flush()
    return _delete(db, losers)


def delete_unused_covers(db: Session, ids: Sequence[int]) -> int:
    """All of them or none: CoverInUseError lists the ones that somebody uses. Returns freed bytes."""
    covers = _load(db, set(ids))
    usage = cover_usage(db, ids)
    used = [c for c in covers if c.id in usage]
    if used:
        raise CoverInUseError(used)
    return _delete(db, covers)
