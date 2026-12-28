"""Asset endpoints: validated uploads, metadata probe, content-addressed storage."""

from __future__ import annotations

import logging
import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...api.deps import get_db, pagination, require_auth
from ...core.config import Settings, get_settings
from ...core.errors import AppError, not_found, payload_too_large, unauthorized, validation_error
from ...core.security import optional_auth
from ...db.models import Asset, Project
from ...engines.ffmpeg import FFmpegAdapter
from ...schemas import AssetRead
from ...services.malware import enforce_scan_result, scan_upload
from ...services.signed_urls import issue_download_url, verify_local_signature
from ...services.storage import build_storage
from ...services.validation import validate_upload
from .projects import get_project

log = logging.getLogger("mediaforge.assets")
router = APIRouter(tags=["assets"])

# Only media kinds are probed; documents and subtitles keep their upload metadata.
PROBED_KINDS = {"video", "audio", "image"}


def asset_read(asset: Asset) -> dict:
    return {
        "id": asset.id,
        "project_id": asset.project_id,
        "original_name": asset.original_name,
        "content_type": asset.content_type,
        "size_bytes": asset.size_bytes,
        "checksum_sha256": asset.checksum_sha256,
        "kind": asset.kind,
        "role": asset.role,
        "status": asset.status,
        "metadata": asset.metadata_json or {},
        "created_at": asset.created_at,
        "download_url": f"/api/v1/assets/{asset.id}/download",
    }


def get_asset(db: Session, asset_id: str) -> Asset:
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise not_found("Asset", asset_id)
    return asset


def _probe_metadata(path, kind: str) -> dict:
    if kind not in ("video", "audio"):
        return {}
    try:
        return FFmpegAdapter(timeout=120).probe(path)
    except Exception as exc:  # noqa: BLE001 - upload stays usable, metadata empty
        log.warning("upload probe failed: %s", exc)
        return {}


@router.post("/projects/{project_id}/assets", response_model=AssetRead, status_code=201)
def upload_asset(
    project_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _auth=Depends(require_auth),
) -> AssetRead:
    project = get_project(db, project_id)
    head = file.file.read(64)
    file.file.seek(0)
    kind, content_type, ext = validate_upload(file.filename or "", head, file.content_type)
    data = file.file.read()
    size = len(data)
    if size > settings.upload_max_bytes:
        raise payload_too_large(
            "Upload exceeds the maximum allowed size",
            {"max_bytes": settings.upload_max_bytes, "size_bytes": size},
        )
    used = db.scalar(
        select(func.coalesce(func.sum(Asset.size_bytes), 0)).where(Asset.project_id == project_id)
    ) or 0
    if int(used) + size > settings.project_quota_bytes:
        raise payload_too_large(
            "Project storage quota exceeded",
            {"quota_bytes": settings.project_quota_bytes, "used_bytes": int(used), "incoming_bytes": size},
        )

    # O5: scan before the bytes are ever written to storage. An infected
    # upload is rejected and never persisted; the outcome is recorded on the
    # asset so the audit trail shows what was actually checked.
    scan = scan_upload(data, settings)
    enforce_scan_result(scan, settings)

    storage = build_storage(settings)
    tmp_path = Path(tempfile.gettempdir()) / f"mf-upload-{uuid.uuid4().hex}{ext}"
    tmp_path.write_bytes(data)
    try:
        stored = storage.save_file(tmp_path, ext)
    finally:
        tmp_path.unlink(missing_ok=True)

    metadata = _probe_metadata(storage.path_for(stored.key) or tmp_path, kind)
    status = "ready" if (metadata or kind in ("document", "subtitle")) else "registered"
    asset = Asset(
        project_id=project.id,
        original_name=file.filename or f"upload{ext}",
        storage_key=stored.key,
        content_type=content_type,
        size_bytes=stored.size_bytes,
        checksum_sha256=stored.sha256,
        kind=kind,
        role="upload",
        status=status,
        metadata_json={**metadata, "malware_scan": scan.as_dict()},
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return AssetRead(**asset_read(asset))


@router.get("/assets/{asset_id}", response_model=AssetRead)
def get_asset_endpoint(
    asset_id: str,
    db: Session = Depends(get_db),
    _auth=Depends(require_auth),
) -> AssetRead:
    return AssetRead(**asset_read(get_asset(db, asset_id)))


class SignedURLRequest(BaseModel):
    expires_seconds: int | None = Field(default=None, ge=60, le=604800)


@router.post("/assets/{asset_id}/signed-url")
def create_signed_url(
    asset_id: str,
    payload: SignedURLRequest | None = None,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _auth=Depends(require_auth),
) -> dict:
    """Mint an expiring download capability for one asset (O5).

    S3 backend: a real SigV4 presigned GET. Local backend: an HMAC-signed URL
    that the download endpoint verifies without a session.
    """
    asset = get_asset(db, asset_id)
    storage = build_storage(settings)
    signed = issue_download_url(
        asset, settings, storage, payload.expires_seconds if payload is not None else None
    )
    return signed.as_dict()


@router.get("/assets/{asset_id}/download")
def download_asset(
    asset_id: str,
    request: Request,
    expires: int | None = Query(default=None),
    signature: str | None = Query(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    auth=Depends(optional_auth),
):
    """Download bytes.

    Requires credentials, or a valid unexpired signed URL for this exact asset.
    """
    if auth is None:
        if expires is None or signature is None:
            raise unauthorized("Provide credentials or a valid signed URL")
        ok, reason = verify_local_signature(asset_id, expires, signature, settings)
        if not ok:
            raise AppError("forbidden", f"Signed URL rejected: {reason}", 403,
                           {"asset_id": asset_id, "reason": reason})

    asset = get_asset(db, asset_id)
    storage = build_storage(settings)
    path = storage.path_for(asset.storage_key)
    if path is None:
        try:
            payload = storage.open(asset.storage_key)
        except Exception as exc:  # noqa: BLE001
            raise not_found("Asset bytes", asset_id) from exc
        tempdir = Path(tempfile.gettempdir())
        path = tempdir / f"mf-download-{asset.id}"
        path.write_bytes(payload)
    return FileResponse(
        path,
        media_type=asset.content_type,
        filename=asset.original_name,
        content_disposition_type="attachment",
    )


__all__ = ["router", "asset_read", "get_asset"]
