"""Object storage abstraction.

Files are stored under content-addressed keys (sha256 of the bytes, never a
user-supplied path). LocalStorage is the default backend; S3Storage implements
the same contract for object stores but is NOT yet verified against a real
provider (recorded limitation - see docs/CORRECTION_REPORT.md).
"""

from __future__ import annotations

import hashlib
import shutil
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from ..core.config import Settings


class StorageError(Exception):
    """Raised for invalid keys or storage failures."""


@dataclass
class Stored:
    key: str
    size_bytes: int
    sha256: str


class ObjectStorage:
    def path_for(self, key: str) -> Path | None:
        raise NotImplementedError

    def save_file(self, source: Path, suffix: str) -> Stored:
        raise NotImplementedError

    def delete(self, key: str) -> None:
        raise NotImplementedError

    def open(self, key: str) -> bytes:
        raise NotImplementedError

    def presign_get(self, key: str, expires_seconds: int = 900) -> str:
        """Return an expiring GET URL for a stored object (S3 only)."""
        raise NotImplementedError

    def health(self) -> tuple[str, str]:
        return "ok", "storage ready"


def _validate_suffix(suffix: str) -> str:
    suffix = (suffix or "").lower()
    if not suffix.startswith("."):
        suffix = f".{suffix}"
    if "/" in suffix or "\\" in suffix or ".." in suffix or " " in suffix:
        raise StorageError(f"invalid suffix: {suffix}")
    if not suffix.isascii() or len(suffix) > 16:
        raise StorageError(f"invalid suffix: {suffix}")
    return suffix


class LocalStorage(ObjectStorage):
    """Content-addressed filesystem storage under a single root."""

    def __init__(self, root: Path | str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        if not key:
            raise StorageError("storage key is required")
        pure = PurePosixPath(key)
        if pure.is_absolute() or ".." in pure.parts or any(part in ("", ".", "\\") for part in pure.parts):
            raise StorageError(f"storage key rejected: {key}")
        resolved = (self.root / pure).resolve()
        try:
            resolved.relative_to(self.root)
        except ValueError as exc:  # path escapes the root
            raise StorageError(f"storage key rejected: {key}") from exc
        return resolved

    def path_for(self, key: str) -> Path | None:
        try:
            path = self._resolve(key)
        except StorageError:
            return None
        return path if path.exists() else None

    def save_file(self, source: Path, suffix: str) -> Stored:
        suffix = _validate_suffix(suffix)
        digest = hashlib.sha256()
        size = 0
        with open(source, "rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
                size += len(chunk)
        sha256 = digest.hexdigest()
        key = f"assets/{sha256[:2]}/{sha256}{suffix}"
        destination = self._resolve(key)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not destination.exists():
            shutil.copyfile(source, destination)
        elif destination.stat().st_size != size:
            raise StorageError(f"content-address collision for {key}")
        return Stored(key=key, size_bytes=size, sha256=sha256)

    def delete(self, key: str) -> None:
        path = self._resolve(key)
        if path.exists():
            path.unlink()

    def open(self, key: str) -> bytes:
        return self._resolve(key).read_bytes()

    def presign_get(self, key: str, expires_seconds: int = 900) -> str:
        raise StorageError(
            "presigned URLs are not available for local storage; "
            "use the HMAC-signed local URL path instead"
        )

    def health(self) -> tuple[str, str]:
        if not self.root.exists():
            return "error", "storage root missing"
        return "ok", f"local storage at {self.root}"


class S3Storage(ObjectStorage):
    """S3-compatible object storage.

    NOTE: unverified against a real provider. Kept behind the same contract so a
    future swap requires no caller changes. Requires boto3 at runtime.
    """

    def __init__(self, settings: Settings):
        try:
            import boto3
            from botocore.client import Config
        except ImportError as exc:
            raise StorageError("boto3 is not installed in this environment") from exc
        if not settings.s3_bucket:
            raise StorageError("MEDIAFORGE_S3_BUCKET must be set for the s3 backend")
        self.bucket = settings.s3_bucket
        # SigV4 explicitly: S3-compatible providers otherwise fall back to the
        # legacy SigV2 presign query (AWSAccessKeyId/Signature/Expires), which is
        # not the signed URL the contract promises.
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            region_name=settings.s3_region or "us-east-1",
            config=Config(signature_version="s3v4"),
        )

    def path_for(self, key: str) -> Path | None:
        return None  # S3 objects have no local path; use open()

    def save_file(self, source: Path, suffix: str) -> Stored:
        _validate_suffix(suffix)
        data = Path(source).read_bytes()
        sha256 = hashlib.sha256(data).hexdigest()
        key = f"assets/{sha256[:2]}/{sha256}{suffix}"
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data)
        return Stored(key=key, size_bytes=len(data), sha256=sha256)

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def open(self, key: str) -> bytes:
        response = self.client.get_object(Bucket=self.bucket, Key=key)
        return response["Body"].read()

    def presign_get(self, key: str, expires_seconds: int = 900) -> str:
        if expires_seconds <= 0 or expires_seconds > 60 * 60 * 24 * 7:
            raise StorageError(
                "S3 presigned URL expiry must be between 1s and 7 days "
                f"(got {expires_seconds}s)"
            )
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=int(expires_seconds),
        )


def build_storage(settings: Settings) -> ObjectStorage:
    if settings.storage_backend == "s3":
        return S3Storage(settings)
    return LocalStorage(settings.storage_root)


__all__ = [
    "LocalStorage", "ObjectStorage", "S3Storage", "StorageError", "Stored",
    "build_storage",
]
