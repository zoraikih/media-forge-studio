"""Manim adapter: renders an allowlisted built-in scene in an isolated venv.

Manim is not part of the narrated-video workflow; it remains an independently
testable adapter. Scenes are allowlisted to avoid executing arbitrary code.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from ..core.config import Settings
from .base import AdapterError, AdapterResult, EngineAdapter, OutputFile, run_process
from .ffmpeg import FFmpegAdapter

ALLOWED_SCENES = {"Phase0Scene"}
ALLOWED_QUALITIES = {"l", "m", "h", "p"}


class ManimAdapter(EngineAdapter):
    name = "manim"
    capabilities = {"manim_render": {"description": "Render a built-in Manim scene"}}

    def __init__(self, settings: Settings):
        self.settings = settings
        self.manim_bin = Path(settings.manim_bin).resolve()
        self.scene_file = Path(settings.manim_scene_file).resolve()

    def validate(self, operation: str, params: dict) -> list[str]:
        if operation != "manim_render":
            return [f"unsupported operation: {operation}"]
        errors: list[str] = []
        if params.get("scene", "Phase0Scene") not in ALLOWED_SCENES:
            errors.append(f"scene must be one of: {', '.join(sorted(ALLOWED_SCENES))}")
        if params.get("quality", "l") not in ALLOWED_QUALITIES:
            errors.append("quality must be one of: l, m, h, p")
        return errors

    def run(
        self,
        operation: str,
        params: dict,
        input_path: Path | None,
        workdir: Path,
        cancel_event: threading.Event,
        log: Callable[[str], None],
        extra_inputs: dict[str, Path] | None = None,
    ) -> AdapterResult:
        if operation != "manim_render":
            raise AdapterError(f"unsupported operation: {operation}", code="unsupported_operation")
        scene = params.get("scene", "Phase0Scene")
        quality = params.get("quality", "l")
        if not self.manim_bin.exists():
            raise AdapterError(f"Manim binary not found: {self.manim_bin}", code="engine_unavailable")
        if not self.scene_file.exists():
            raise AdapterError(f"Manim scene file not found: {self.scene_file}", code="input_invalid")
        args = [str(self.manim_bin), f"-q{quality}", "--media_dir", str(workdir),
                str(self.scene_file), scene]
        log(f"rendering Manim scene {scene} at quality {quality}")
        rc, _stdout, stderr = run_process(args, self.scene_file.parent, cancel_event,
                                          int(params.get("timeout_s") or 600), log)
        if rc != 0:
            raise AdapterError(
                "Manim render failed", code="render_failed",
                stderr_tail=stderr.decode("utf-8", "replace")[-1000:],
            )
        candidates = sorted(workdir.rglob(f"{scene}.mp4"))
        if not candidates:
            raise AdapterError("Manim did not produce an MP4", code="render_failed")
        output = candidates[-1]
        return AdapterResult(
            outputs=[OutputFile(path=output, suffix=".mp4", kind="video",
                                content_type="video/mp4", label="manim_video")],
            metadata={"scene": scene, "quality": quality,
                      "duration_s": FFmpegAdapter().probe(output)["duration_s"]},
        )

    def probe(self, path: Path) -> dict:
        return FFmpegAdapter().probe(path)

    def health(self) -> tuple[str, str]:
        if not self.manim_bin.exists():
            return "degraded", "isolated Manim venv not found"
        return "ok", f"manim {self.manim_bin} (isolated venv)"
