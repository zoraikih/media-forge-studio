"""auto-editor adapter: silence-aware rough cut.

Independently testable; not part of the narrated-video workflow. The edit
decision list is not preserved yet (Phase 3), so this adapter is documented as
producing a cut video only.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from ..core.config import Settings
from .base import AdapterError, AdapterResult, EngineAdapter, OutputFile, run_process
from .ffmpeg import FFmpegAdapter


class AutoEditorAdapter(EngineAdapter):
    name = "auto-editor"
    capabilities = {"auto_silence_cut": {"description": "Cut silence from a video using an audio threshold"}}

    def __init__(self, settings: Settings):
        self.settings = settings

    def validate(self, operation: str, params: dict) -> list[str]:
        if operation != "auto_silence_cut":
            return [f"unsupported operation: {operation}"]
        threshold = params.get("threshold_percent", 4)
        if not isinstance(threshold, int) or not 1 <= threshold <= 50:
            return ["threshold_percent must be an integer between 1 and 50"]
        return []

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
        if operation != "auto_silence_cut":
            raise AdapterError(f"unsupported operation: {operation}", code="unsupported_operation")
        if input_path is None:
            raise AdapterError("auto_silence_cut requires a video input", code="input_missing")
        threshold = int(params.get("threshold_percent", 4))
        out_path = workdir / "edited.mp4"
        args = ["auto-editor", str(input_path), "--edit", f"audio:threshold={threshold}%",
                "--no-open", "-q", "-o", str(out_path)]
        log(f"cutting silence with threshold {threshold}%")
        rc, _stdout, stderr = run_process(args, workdir, cancel_event,
                                          int(params.get("timeout_s") or 600), log)
        if rc != 0 or not out_path.exists():
            raise AdapterError(
                "auto-editor failed to cut the video", code="edit_failed",
                stderr_tail=stderr.decode("utf-8", "replace")[-1000:],
            )
        return AdapterResult(
            outputs=[OutputFile(path=out_path, suffix=".mp4", kind="video",
                                content_type="video/mp4", label="silence_cut_video")],
            metadata={"threshold_percent": threshold,
                      "duration_s": FFmpegAdapter().probe(out_path)["duration_s"]},
        )

    def probe(self, path: Path) -> dict:
        return FFmpegAdapter().probe(path)

    def health(self) -> tuple[str, str]:
        try:
            rc, out, err = run_process(["auto-editor", "--version"], Path("."), None, 30, None)
            if rc == 0:
                return "ok", (out or err).decode("utf-8", "replace").strip()[:120]
            return "degraded", "auto-editor unavailable"
        except Exception:  # noqa: BLE001
            return "degraded", "auto-editor unavailable"
