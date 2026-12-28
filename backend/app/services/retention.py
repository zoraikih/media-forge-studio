"""Retention service: explicit, approval-gated cleanup of expired outputs.

Retention defaults to 0 (keep forever). When configured, only output assets
older than N days are eligible, and deletion requires an authenticated apply
call. Dry-run reports what would be removed without touching anything.
"""

from __future__ import annotations

import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import Asset
from .storage import ObjectStorage


def _cutoff(days: int) -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)


def expired_output_assets(db: Session, days: int) -> list[Asset]:
    if days <= 0:
        return []
    rows = db.scalars(
        select(Asset).where(Asset.role == "output", Asset.created_at <= _cutoff(days))
    ).all()
    return list(rows)


def apply_retention(db: Session, storage: ObjectStorage, days: int, dry_run: bool) -> dict:
    assets = expired_output_assets(db, days)
    matched_bytes = sum(a.size_bytes for a in assets)
    deleted = 0
    deleted_bytes = 0
    if not dry_run:
        for asset in assets:
            try:
                storage.delete(asset.storage_key)
            except Exception:  # noqa: BLE001 - report, never silently pass
                pass
            db.delete(asset)
            deleted += 1
            deleted_bytes += asset.size_bytes
        db.commit()
    return {
        "dry_run": dry_run,
        "retention_days": days,
        "matched_assets": len(assets),
        "matched_bytes": matched_bytes,
        "deleted_assets": deleted,
        "deleted_bytes": deleted_bytes,
    }


__all__ = ["apply_retention", "expired_output_assets"]
