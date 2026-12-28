"""WhisperX adapter (real transcription in a subprocess).

Executed through run_process so cancellation, timeout and memory limits apply.
Models are pre-provisioned (local paths); no network access is needed.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import threading
from pathlib import Path
from typing import Callable

from ..core.config import Settings
from .base import AdapterError, AdapterResult, EngineAdapter, OutputFile, run_process

BACKEND_DIR = Path(__file__).resolve().parents[2]
ALLOWED_MODELS = ("tiny", "base", "small")


class WhisperXAdapter(EngineAdapter):
    name = "whisperx"
    capabilities = {
        "transcribe": {
            "description": "Transcribe speech with segment and word timestamps",
            "params": {"language": {"default": "auto"}, "model": {"enum": list(ALLOWED_MODELS), "default": "base"}},
        }
    }

    def __init__(self, settings: Settings):
        self.settings = settings
        self.version = self._version()

    @staticmethod
    def _version() -> str:
        try:
            from importlib.metadata import version

            return version("whisperx")
        except Exception:  # noqa: BLE001
            return "unknown"

    def validate(self, operation: str, params: dict) -> list[str]:
        if operation != "transcribe":
            return [f"unsupported operation: {operation}"]
        errors: list[str] = []
        model = params.get("model", "base")
        if model not in ALLOWED_MODELS:
            errors.append(f"model must be one of: {', '.join(ALLOWED_MODELS)}")
        language = params.get("language", "auto")
        if language not in ("auto", "und") and not (isinstance(language, str) and 2 <= len(language) <= 3):
            errors.append("language must be 'auto' or an ISO code like 'ar' or 'en'")
        return errors

    def _model_path(self, model_name: str) -> Path:
        path = Path(self.settings.models_dir) / f"faster-whisper-{model_name}"
        if not path.exists():
            raise AdapterError(
                f"ASR model is not provisioned: {path}", code="model_missing",
            )
        return path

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
        if operation != "transcribe":
            raise AdapterError(f"unsupported operation: {operation}", code="unsupported_operation")
        if input_path is None:
            raise AdapterError("transcribe requires an audio input", code="input_missing")
        model_name = params.get("model", "base")
        language = params.get("language", "auto")
        model_path = self._model_path(model_name)
        timeout = int(params.get("timeout_s") or 900)
        args = [
            sys.executable, "-m", "app.engines.whisperx_job",
            str(input_path), str(workdir), str(model_path), str(language), str(model_name),
        ]
        log(f"transcribing with WhisperX {model_name} (language={language})")
        rc, stdout, stderr = run_process(args, BACKEND_DIR, cancel_event, timeout, log)
        if rc != 0:
            raise AdapterError(
                "WhisperX transcription failed",
                code="transcription_failed",
                stderr_tail=stderr.decode("utf-8", "replace")[-1000:],
            )
        transcript = workdir / "transcript.json"
        srt = workdir / "transcript.srt"
        if not transcript.exists() or not srt.exists():
            raise AdapterError("WhisperX did not produce a transcript", code="transcription_failed")
        payload = json.loads(transcript.read_text())
        log((stdout or b"").decode("utf-8", "replace").strip().splitlines()[-1] if (stdout or b"").strip() else "transcription complete")
        return AdapterResult(
            outputs=[
                OutputFile(path=srt, suffix=".srt", kind="subtitle",
                           content_type="application/x-subrip", label="transcript_srt"),
                OutputFile(path=transcript, suffix=".json", kind="document",
                           content_type="application/json", label="transcript_json"),
            ],
            metadata={
                "engine": "WhisperX", "model": model_name, "language": payload.get("language"),
                "duration_s": payload.get("duration_s"), "segments": len(payload.get("segments", [])),
                "words": len(payload.get("words", [])), "aligner": payload.get("aligner"),
                "aligner_error": payload.get("aligner_error"),
            },
        )

    def probe(self, path: Path) -> dict:
        return {}

    def health(self) -> tuple[str, str]:
        missing = []
        if importlib.util.find_spec("whisperx") is None:
            missing.append("whisperx module")
        if importlib.util.find_spec("torch") is None:
            missing.append("torch")
        models = Path(self.settings.models_dir) / "faster-whisper-base"
        if not models.exists():
            missing.append("pre-provisioned base model")
        if missing:
            return "degraded", "missing: " + ", ".join(missing)
        return "ok", f"whisperx {self.version} + pre-provisioned models"
