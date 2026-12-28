"""Remotion adapter: captioned narration video and 3D intro rendering.

The adapter writes explicit props (never model-supplied code) and invokes the
Remotion CLI inside the self-contained Node project. Chrome Headless Shell and
WebGL come from that project; headless WebGL uses --gl=swangle (SwiftShader).
"""

from __future__ import annotations

import json
import shutil
import threading
from pathlib import Path
from typing import Callable

from ..core.config import Settings
from .base import AdapterError, AdapterResult, EngineAdapter, OutputFile, run_process
from .ffmpeg import FFmpegAdapter

ALLOWED_COMPOSITIONS = {"SolarSystemScene", "ThreeValidation", "MaterialScene", "ParticlesScene"}


def parse_srt(path: Path) -> list[dict]:
    def stamp(value: str) -> float:
        value = value.strip().replace(",", ".")
        hours, minutes, rest = value.split(":")
        return int(hours) * 3600 + int(minutes) * 60 + float(rest)

    segments: list[dict] = []
    for block in path.read_text(errors="replace").replace("\r\n", "\n").split("\n\n"):
        lines = [line for line in block.splitlines() if line.strip()]
        if len(lines) >= 3 and "-->" in lines[1]:
            try:
                start_raw, end_raw = lines[1].split("-->")
                segments.append({
                    "start": round(stamp(start_raw), 3),
                    "end": round(stamp(end_raw), 3),
                    "text": " ".join(lines[2:]).strip(),
                })
            except (ValueError, IndexError):
                continue
    return [s for s in segments if s["end"] > s["start"]]


class RemotionAdapter(EngineAdapter):
    name = "remotion"
    capabilities = {
        "render_narrated": {"description": "Render a captioned narration video from audio and subtitles"},
        "render_intro": {"description": "Render a short Three.js intro scene"},
    }

    def __init__(self, settings: Settings):
        self.settings = settings
        self.project_dir = Path(settings.remotion_project_dir).resolve()
        self.version = self._version()

    def _version(self) -> str:
        package = self.project_dir / "node_modules" / "remotion" / "package.json"
        try:
            return json.loads(package.read_text()).get("version", "unknown")
        except Exception:  # noqa: BLE001
            return "unknown"

    def validate(self, operation: str, params: dict) -> list[str]:
        if operation == "render_narrated":
            errors: list[str] = []
            if not str(params.get("title", "")).strip():
                errors.append("title is required")
            language = params.get("language", "auto")
            if language not in ("auto", "ar", "en"):
                errors.append("language must be auto, ar or en")
            return errors
        if operation == "render_intro":
            composition = params.get("composition", "SolarSystemScene")
            if composition not in ALLOWED_COMPOSITIONS:
                return [f"composition must be one of: {', '.join(sorted(ALLOWED_COMPOSITIONS))}"]
            return []
        return [f"unsupported operation: {operation}"]

    def _ensure_project(self) -> None:
        if not self.project_dir.exists():
            raise AdapterError(
                f"Remotion project not found at {self.project_dir}", code="engine_unavailable"
            )
        (self.project_dir / "public" / "media").mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _duration(path: Path) -> float:
        rc, out, err = run_process(
            ["ffprobe", "-v", "error", "-print_format", "json",
             "-show_format", "-show_streams", str(path)],
            path.parent, None, 120, None,
        )
        if rc != 0:
            raise AdapterError("ffprobe failed on narration audio", code="probe_failed",
                               stderr_tail=err.decode("utf-8", "replace")[-400:])
        data = json.loads(out.decode("utf-8", "replace"))
        duration = data.get("format", {}).get("duration")
        return float(duration) if duration else 0.0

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
        self._ensure_project()
        timeout = int(params.get("timeout_s") or (900 if operation == "render_narrated" else 300))

        if operation == "render_narrated":
            if input_path is None:
                raise AdapterError("render_narrated requires narration audio", code="input_missing")
            srt_path = (extra_inputs or {}).get("srt")
            if srt_path is None:
                raise AdapterError("render_narrated requires subtitles", code="input_missing")
            segments = parse_srt(srt_path)
            if not segments:
                raise AdapterError("subtitle file is empty or unparseable", code="input_invalid")

            media_name = f"{input_path.stem}{input_path.suffix or '.wav'}"
            destination = self.project_dir / "public" / "media" / media_name
            if not destination.exists():
                shutil.copyfile(input_path, destination)
            duration = self._duration(input_path)
            title = str(params.get("title", "Narrated video"))[:160]
            language = params.get("language", "auto")
            props = {
                "title": title, "language": language, "audioFile": f"media/{media_name}",
                "segments": segments, "durationSeconds": round(duration, 3),
                "width": 1920, "height": 1080, "fps": 30,
            }
            props_path = workdir / "props.json"
            props_path.write_text(json.dumps(props, ensure_ascii=False))
            out_path = workdir / "narrated.mp4"
            args = ["npx", "remotion", "render", "src/index.ts", "NarrationVideo", str(out_path),
                    f"--props={props_path}", "--codec=h264", "--gl=swangle", "--concurrency=2"]
            log(f"rendering narrated video: {len(segments)} captions, {duration:.1f}s audio")
            rc, _stdout, stderr = run_process(args, self.project_dir, cancel_event, timeout, log)
            if rc != 0:
                raise AdapterError(
                    "Remotion failed to render the narrated video",
                    code="render_failed",
                    stderr_tail=stderr.decode("utf-8", "replace")[-1000:],
                )
            return AdapterResult(
                outputs=[OutputFile(path=out_path, suffix=".mp4", kind="video",
                                     content_type="video/mp4", label="narrated_video")],
                metadata={"title": title, "language": language, "duration_s": duration,
                          "captions": len(segments), "audio": media_name},
            )

        if operation == "render_intro":
            composition = params.get("composition", "SolarSystemScene")
            out_path = workdir / "intro.mp4"
            args = ["npx", "remotion", "render", "src/index.ts", composition, str(out_path),
                    "--codec=h264", "--gl=swangle", "--concurrency=2"]
            log(f"rendering Three.js intro: {composition}")
            rc, _stdout, stderr = run_process(args, self.project_dir, cancel_event, timeout, log)
            if rc != 0:
                raise AdapterError(
                    "Remotion failed to render the intro",
                    code="render_failed",
                    stderr_tail=stderr.decode("utf-8", "replace")[-1000:],
                )
            return AdapterResult(
                outputs=[OutputFile(path=out_path, suffix=".mp4", kind="video",
                                     content_type="video/mp4", label="intro_video")],
                metadata={"composition": composition},
            )

        raise AdapterError(f"unsupported operation: {operation}", code="unsupported_operation")

    def probe(self, path: Path) -> dict:
        return FFmpegAdapter().probe(path)

    def health(self) -> tuple[str, str]:
        package = self.project_dir / "node_modules" / "remotion" / "package.json"
        if not package.exists():
            return "degraded", "remotion project not installed in this environment"
        shell = self.project_dir / "node_modules" / ".remotion" / "chrome-headless-shell"
        detail = f"remotion {self.version}"
        detail += ", chrome headless shell present" if shell.exists() else ", chrome headless shell missing"
        detail += ", WebGL via swangle (ANGLE unavailable on this host)"
        return "ok", detail
