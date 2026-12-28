"""Upload validation: extension allowlist, MIME type, magic bytes."""

from __future__ import annotations

from pathlib import PurePosixPath

from ..core.errors import unsupported_media

# extension -> (kind, content type)
ALLOWED_EXTENSIONS: dict[str, tuple[str, str]] = {
    ".mp4": ("video", "video/mp4"),
    ".mov": ("video", "video/quicktime"),
    ".webm": ("video", "video/webm"),
    ".mp3": ("audio", "audio/mpeg"),
    ".wav": ("audio", "audio/wav"),
    ".aac": ("audio", "audio/aac"),
    ".flac": ("audio", "audio/flac"),
    ".png": ("image", "image/png"),
    ".jpg": ("image", "image/jpeg"),
    ".jpeg": ("image", "image/jpeg"),
    ".webp": ("image", "image/webp"),
    ".srt": ("subtitle", "application/x-subrip"),
    ".vtt": ("subtitle", "text/vtt"),
    ".json": ("document", "application/json"),
    ".txt": ("document", "text/plain"),
}


def filename_parts(filename: str) -> tuple[str, str, str, str]:
    """Return (extension, kind, content_type, base_name) or raise 415."""
    name = PurePosixPath(filename or "").name
    if not name:
        raise unsupported_media("Filename is required")
    ext = PurePosixPath(name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise unsupported_media(
            f"File extension '{ext or 'none'}' is not allowed",
            {"allowed": sorted(ALLOWED_EXTENSIONS)},
        )
    kind, content_type = ALLOWED_EXTENSIONS[ext]
    return ext, kind, content_type, name


def sniff_kind(head: bytes, declared_kind: str, ext: str) -> str:
    """Best-effort magic-byte sniffing. Text formats are decoded as UTF-8."""
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image"
    if head[:4] == b"fLaC":
        return "audio"
    if head[:3] == b"ID3" or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0):
        return "audio"
    if head[:4] == b"\x1aE\xdf\xa3":  # EBML / WebM/MKV
        return "video"
    if head[:4] == b"\x89PNG":
        return "image"
    if head[:3] == b"\xff\xd8\xff":
        return "image"
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return "video"
    if declared_kind in ("document", "subtitle"):
        try:
            head.decode("utf-8")
            return declared_kind
        except UnicodeDecodeError:
            return "unknown"
    return "unknown"


def validate_upload(filename: str, head: bytes, declared_content_type: str | None) -> tuple[str, str, str]:
    """Validate filename + magic bytes, return (kind, content_type, ext)."""
    ext, kind, content_type, _name = filename_parts(filename)
    sniffed = sniff_kind(head, kind, ext)
    if sniffed == "unknown":
        raise unsupported_media(
            "File content does not match a supported media type",
            {"extension": ext, "declared_kind": kind},
        )
    if kind in ("video", "audio", "image") and sniffed != kind:
        raise unsupported_media(
            "File content does not match its extension",
            {"extension": ext, "expected_kind": kind, "detected_kind": sniffed},
        )
    return kind, (declared_content_type or content_type), ext
