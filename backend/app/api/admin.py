"""Superadmin-only: features per account, uploads that went wrong, and a usage overview (who joined, which parts
they use).

The overview has only counts and dates that the app already stores for its own work (no new tracking, no content
such as video titles, tokens or lesson names). Teachers should know this page exists.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import case, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.features import FEATURES, feature_enabled
from app.core.secret_store import get_shared_youtube_token, get_user_youtube_token
from app.core.security import require_superadmin
from app.models.entities import ScheduleSlot, Thumbnail, UploadRecord, User, UserFeature
from app.services.problem_service import PROBLEM_DAYS, list_problems, set_resolved
from app.services.storage_service import storage_usage

router = APIRouter(prefix="/api/admin", tags=["admin"])

ACTIVE_DAYS = 30


def _iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:  # SQLite returns UTC without the offset
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


@router.get("/stats", summary="Usage statistics")
def usage_stats(_: User = Depends(require_superadmin), db: Session = Depends(get_db)) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=ACTIVE_DAYS)

    uploaded = UploadRecord.youtube_status == "uploaded"
    up_rows = (
        db.query(
            UploadRecord.user_id,
            func.sum(case((uploaded, 1), else_=0)),
            func.sum(case((uploaded & (UploadRecord.created_at >= since), 1), else_=0)),
            func.sum(case((UploadRecord.youtube_status == "failed", 1), else_=0)),
            func.sum(case((UploadRecord.lms_status == "synced", 1), else_=0)),
            func.max(case((uploaded, UploadRecord.created_at), else_=None)),
            func.max(case((UploadRecord.lms_status == "synced", UploadRecord.updated_at), else_=None)),
        )
        .group_by(UploadRecord.user_id)
        .all()
    )
    uploads = {
        uid: {
            "videos_total": int(total or 0),
            "videos_recent": int(recent or 0),
            "videos_failed": int(failed or 0),
            "lms_synced": int(synced or 0),
            "last_upload_at": last_up,
            "last_lms_sync_at": last_sync,
        }
        for uid, total, recent, failed, synced, last_up, last_sync in up_rows
    }
    slots = dict(db.query(ScheduleSlot.user_id, func.count(ScheduleSlot.id)).group_by(ScheduleSlot.user_id).all())
    thumbs = dict(
        db.query(Thumbnail.user_id, func.count(Thumbnail.id))
        .filter(Thumbnail.is_shared.is_(False))
        .group_by(Thumbnail.user_id)
        .all()
    )
    shared_channel = get_shared_youtube_token() is not None

    teachers = []
    for u in db.query(User).order_by(User.created_at).all():
        up = uploads.get(u.id, {})
        has_personal = get_user_youtube_token(u.id) is not None  # local file check, no Google call
        last_up = _aware(up.get("last_upload_at"))
        teachers.append(
            {
                "id": u.id,
                "name": u.name,
                "email": u.email,
                "role": u.role,
                "joined_at": _iso(u.created_at),
                "youtube": "personal" if has_personal else ("shared" if shared_channel else "none"),
                "lms_token_set": bool(u.lms_token_encrypted),
                "lms_token_ok": u.lms_last_api_ok,
                "lms_checked_at": _iso(u.lms_last_checked_at),
                "lms_synced": up.get("lms_synced", 0),
                "last_lms_sync_at": _iso(up.get("last_lms_sync_at")),
                "videos_total": up.get("videos_total", 0),
                "videos_recent": up.get("videos_recent", 0),
                "videos_failed": up.get("videos_failed", 0),
                "last_upload_at": _iso(last_up),
                "schedule_slots": int(slots.get(u.id, 0)),
                "calendar_sync": bool(u.google_calendar_sync_enabled),
                "own_thumbnails": int(thumbs.get(u.id, 0)),
                "active_recently": bool(last_up and last_up >= since),
            }
        )

    return {
        "active_days": ACTIVE_DAYS,
        "generated_at": now.isoformat(),
        "totals": {
            "users": len(teachers),
            "active_recently": sum(t["active_recently"] for t in teachers),
            "with_schedule": sum(t["schedule_slots"] > 0 for t in teachers),
            "using_lms": sum(t["lms_synced"] > 0 for t in teachers),
            "videos_total": sum(t["videos_total"] for t in teachers),
            "videos_recent": sum(t["videos_recent"] for t in teachers),
            "lms_synced": sum(t["lms_synced"] for t in teachers),
        },
        "teachers": teachers,
    }


@router.get(
    "/storage",
    summary="Disk usage",
    description="Counted at most once an hour; `refresh=true` counts again.",
)
def storage(
    refresh: bool = False, _: User = Depends(require_superadmin), db: Session = Depends(get_db)
) -> Dict[str, Any]:
    covers = (
        db.query(User.name, func.count(Thumbnail.id), func.sum(Thumbnail.size_bytes))
        .join(Thumbnail, Thumbnail.user_id == User.id)
        .group_by(User.id, User.name)
        .order_by(func.sum(Thumbnail.size_bytes).desc())
        .all()
    )
    return {
        **storage_usage(db, refresh=refresh),
        "covers_by_teacher": [{"name": name, "count": count, "bytes": int(size or 0)} for name, count, size in covers],
    }


@router.get(
    "/problems",
    summary="Upload errors of the last 14 days",
    description=(
        "YouTube, LMS and cover or playlist errors of every teacher. YouTube and LMS errors disappear once "
        "a new try succeeds; cover and playlist ones only when marked as solved."
    ),
)
def problems(_: User = Depends(require_superadmin), db: Session = Depends(get_db)) -> Dict[str, Any]:
    return {"days": PROBLEM_DAYS, "problems": list_problems(db)}


class ResolveRequest(BaseModel):
    resolved: bool


@router.put(
    "/problems/{record_id}/resolved",
    summary="Mark an error as solved",
    description=(
        "`resolved=false` puts it back on the list. A different error of the same record is shown again."
    ),
)
def resolve_problem(
    record_id: int, req: ResolveRequest, _: User = Depends(require_superadmin), db: Session = Depends(get_db)
) -> Dict[str, Any]:
    if not set_resolved(db, record_id, req.resolved):
        raise HTTPException(status_code=404, detail="Цієї помилки вже немає. Оновіть список")
    return {"id": record_id, "resolved": req.resolved}


# --- Features per account --------------------------------------------------------------------

def _account(u: User) -> Dict[str, Any]:
    return {
        "id": u.id,
        "name": u.name,
        "email": u.email,
        "role": u.role,
        "features": {key: feature_enabled(u, key) for key in FEATURES},
        "locked": u.role == "superadmin",  # has everything, nothing to switch
    }


@router.get("/features", summary="Optional features and who has them")
def list_features(_: User = Depends(require_superadmin), db: Session = Depends(get_db)) -> Dict[str, Any]:
    users = db.query(User).options(selectinload(User.features)).order_by(User.created_at, User.id).all()
    return {
        "features": [
            {"key": f.key, "label": f.label, "description": f.description, "requires": f.requires}
            for f in FEATURES.values()
        ],
        "accounts": [_account(u) for u in users],
    }


class FeatureToggle(BaseModel):
    enabled: bool


@router.put(
    "/users/{user_id}/features/{key}",
    summary="Turn a feature on or off for an account",
    description=(
        "Keys: `calendar`, `gradebook`, `gradebook_autofill`. Turning one off only hides it: connections "
        "and bindings stay."
    ),
)
def set_feature(
    user_id: int,
    key: str,
    req: FeatureToggle,
    _: User = Depends(require_superadmin),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Turning a feature off only hides it: the teacher's connection and bindings stay for next time."""
    feature = FEATURES.get(key)
    target = db.get(User, user_id)
    if feature is None or target is None:
        raise HTTPException(status_code=404, detail="Акаунт або фічу не знайдено")
    if target.role == "superadmin":
        raise HTTPException(status_code=400, detail="Суперадмін завжди має всі фічі")
    if req.enabled and feature.requires and not feature_enabled(target, feature.requires):
        raise HTTPException(status_code=400, detail=f"Спершу увімкніть «{FEATURES[feature.requires].label}»")

    granted = next((f for f in target.features if f.feature == key), None)
    if req.enabled and granted is None:
        target.features.append(UserFeature(feature=key))
    elif not req.enabled and granted is not None:
        target.features.remove(granted)
    try:
        db.commit()
    except IntegrityError:  # the same switch pressed twice at once: it is already on
        db.rollback()
    db.refresh(target)
    return {"account": _account(target)}
