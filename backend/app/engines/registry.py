"""Engine registry: static metadata, health checks, and job-kind routing."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from ..core.config import Settings

ENGINE_SPECS: list[dict] = [
    {
        "name": "ffmpeg",
        "adapter": "ffmpeg",
        "version": "runtime",
        "description": "FFmpeg / FFprobe processing, concatenation and validation",
        "capabilities": {"probe": {"implemented": True}, "extract_audio": {"implemented": True},
                         "concat": {"implemented": True}, "validate": {"implemented": True}},
    },
    {
        "name": "whisperx",
        "adapter": "whisperx",
        "version": "3.8.6",
        "description": "WhisperX speech transcription with word timestamps",
        "capabilities": {"transcribe": {"implemented": True}},
    },
    {
        "name": "remotion",
        "adapter": "remotion",
        "version": "4.0.551",
        "description": "Remotion captioned video and Three.js intro rendering",
        "capabilities": {"render_narrated": {"implemented": True},
                         "render_intro": {"implemented": True}},
    },
    {
        "name": "manim",
        "adapter": "manim",
        "version": "0.22.1",
        "description": "Manim scientific animation (isolated environment)",
        "capabilities": {"manim_render": {"implemented": True}},
    },
    {
        "name": "three",
        "adapter": "three",
        "version": "r188",
        "description": "Three.js 3D scenes integrated with Remotion",
        "capabilities": {"render_scene": {"implemented": True}},
    },
    {
        "name": "auto-editor",
        "adapter": "auto-editor",
        "version": "31.13.0",
        "description": "auto-editor silence-aware rough cut (independently testable)",
        "capabilities": {"auto_silence_cut": {"implemented": True}},
    },
]


def adapter_for(kind: str, settings: Settings | None = None):
    """Return the adapter that can execute a job kind, or None."""
    if kind in ("probe", "extract_audio", "concat", "validate"):
        from .ffmpeg import FFmpegAdapter

        return FFmpegAdapter(timeout=settings.job_timeout_seconds if settings is not None else 300)
    if kind == "transcribe":
        from .whisperx import WhisperXAdapter

        return WhisperXAdapter(settings) if settings is not None else None
    if kind in ("render_narrated", "render_intro"):
        from .remotion import RemotionAdapter

        return RemotionAdapter(settings) if settings is not None else None
    if kind == "manim_render":
        from .manim import ManimAdapter

        return ManimAdapter(settings) if settings is not None else None
    if kind == "auto_silence_cut":
        from .auto_editor import AutoEditorAdapter

        return AutoEditorAdapter(settings) if settings is not None else None
    return None


def _tool_version(tool: str) -> str | None:
    import subprocess

    try:
        out = subprocess.run([tool, "-version"], capture_output=True, text=True, timeout=15)
        if out.returncode == 0:
            return out.stdout.splitlines()[0]
    except Exception:  # noqa: BLE001
        return None
    return None


def _av_version() -> str | None:
    try:
        from importlib.metadata import version

        return version("av")
    except Exception:  # noqa: BLE001
        return None


def check_engine_health(name: str, settings: Settings) -> tuple[str, str]:
    """Real, fast health checks. Deeper engine checks belong to the worker."""
    if name == "ffmpeg":
        versions = []
        for tool in ("ffmpeg", "ffprobe"):
            info = _tool_version(tool)
            if info is None:
                return "error", f"{tool} is not available on this host"
            versions.append(info)
        return "ok", " | ".join(versions)

    if name == "whisperx":
        missing = []
        if importlib.util.find_spec("whisperx") is None:
            missing.append("whisperx module")
        if importlib.util.find_spec("torch") is None:
            missing.append("torch")
        models = Path(settings.models_dir) / "faster-whisper-base"
        if not models.exists():
            missing.append("pre-provisioned base model")
        if missing:
            return "degraded", "missing: " + ", ".join(missing)
        return "ok", "whisperx + torch + pre-provisioned base model"

    if name in ("remotion", "three"):
        root = Path(settings.remotion_project_dir)
        package = root / "node_modules" / "remotion" / "package.json"
        three = root / "node_modules" / "three" / "package.json"
        if not package.exists():
            return "degraded", "remotion project not installed in this environment"
        detail = "remotion installed"
        if three.exists():
            detail += ", three installed"
        shell = root / "node_modules" / ".remotion" / "chrome-headless-shell"
        detail += ", chrome headless shell present" if shell.exists() else ", chrome headless shell missing"
        detail += ", WebGL via swangle (ANGLE unavailable on this host)"
        return "ok", detail

    if name == "manim":
        manim_bin = Path(settings.manim_bin)
        if not manim_bin.exists():
            return "degraded", "isolated Manim venv not found"
        av_version = _av_version() or "unknown"
        return "ok", f"manim {manim_bin} (isolated venv); API env PyAV {av_version}"

    if name == "auto-editor":
        version = _tool_version("auto-editor")
        if version is None:
            return "degraded", "auto-editor unavailable"
        return "ok", version

    return "unknown", "no health check defined"


def engine_names() -> list[str]:
    return [spec["name"] for spec in ENGINE_SPECS]


def read_package_version(package_json: Path) -> str | None:
    try:
        return json.loads(package_json.read_text()).get("version")
    except Exception:  # noqa: BLE001
        return None
