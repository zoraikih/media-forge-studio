"""FFmpeg / FFprobe adapter (real execution, no shell).

Operations:
- probe: structured media metadata (ffprobe)
- extract_audio: audio extraction to AAC/MP3/PCM
- concat: concatenate an optional intro with the main composition (re-encoded)
- validate: ffprobe + full decode, emitting a validation report
"""

from __future__ import annotations

import datetime
import json
import threading
from pathlib import Path
from typing import Callable

from .base import AdapterError, AdapterResult, EngineAdapter, OutputFile, run_process

CODEC_ARGS = {"aac": "aac", "mp3": "libmp3lame", "wav": "pcm_s16le"}
EXTENSIONS = {"aac": "m4a", "mp3": "mp3", "wav": "wav"}
CONTENT_TYPES = {"aac": "audio/mp4", "mp3": "audio/mpeg", "wav": "audio/wav"}


class FFmpegAdapter(EngineAdapter):
    name = "ffmpeg"
    capabilities = {
        "probe": {"description": "Inspect media metadata with ffprobe", "params": {}},
        "extract_audio": {
            "description": "Extract the audio track from a media file",
            "params": {"codec": {"enum": ["aac", "mp3", "wav"], "default": "aac"},
                       "bitrate_kbps": {"min": 64, "max": 320, "default": 192}},
        },
        "concat": {"description": "Concatenate an optional intro and the main video (re-encoded)"},
        "validate": {"description": "ffprobe plus full decode validation report"},
    }

    def __init__(self, timeout: int = 300):
        self.timeout = timeout
        self.version = self._tool_version("ffprobe")

    def _tool_version(self, tool: str) -> str:
        try:
            rc, out, _err = run_process([tool, "-version"], Path("."), None, 15, None)
            if rc == 0:
                return out.decode("utf-8", "replace").splitlines()[0].split()[-1]
            return "unknown"
        except Exception:  # noqa: BLE001
            return "unknown"

    @staticmethod
    def _timeout(params: dict, default: int) -> int:
        try:
            value = int(params.get("timeout_s") or default)
        except (TypeError, ValueError):
            value = default
        return max(1, min(value, 3600))

    def validate(self, operation: str, params: dict) -> list[str]:
        errors: list[str] = []
        if operation == "probe":
            return errors
        if operation == "extract_audio":
            codec = params.get("codec", "aac")
            bitrate = params.get("bitrate_kbps", 192)
            if codec not in CODEC_ARGS:
                errors.append("codec must be one of: aac, mp3, wav")
            if not isinstance(bitrate, int) or not 64 <= bitrate <= 320:
                errors.append("bitrate_kbps must be an integer between 64 and 320")
            return errors
        if operation in ("concat", "validate"):
            return errors
        errors.append(f"unsupported operation: {operation}")
        return errors

    def probe(self, path: Path) -> dict:
        rc, out, err = run_process(
            ["ffprobe", "-v", "error", "-print_format", "json",
             "-show_format", "-show_streams", str(path)],
            Path(path).parent, None, 120, None,
        )
        if rc != 0:
            raise AdapterError(
                "ffprobe failed to read the file",
                code="probe_failed",
                stderr_tail=err.decode("utf-8", "replace")[-600:],
            )
        data = json.loads(out.decode("utf-8", "replace"))
        fmt = data.get("format", {})
        return {
            "duration_s": float(fmt["duration"]) if fmt.get("duration") else None,
            "format_name": fmt.get("format_name"),
            "size_bytes": int(fmt["size"]) if fmt.get("size") else None,
            "streams": [
                {"type": s.get("codec_type"), "codec": s.get("codec_name"),
                 "width": s.get("width"), "height": s.get("height"),
                 "fps": s.get("r_frame_rate"), "sample_rate": s.get("sample_rate"),
                 "channels": s.get("channels")}
                for s in data.get("streams", [])
            ],
        }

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
        timeout = self._timeout(params, self.timeout)
        if operation == "probe":
            if input_path is None:
                raise AdapterError("probe requires an input file", code="input_missing")
            return AdapterResult(metadata=self.probe(input_path))

        if operation == "extract_audio":
            if input_path is None:
                raise AdapterError("extract_audio requires an input file", code="input_missing")
            codec = params.get("codec", "aac")
            bitrate = int(params.get("bitrate_kbps", 192))
            ext = EXTENSIONS[codec]
            out_path = workdir / f"audio.{ext}"
            args = ["ffmpeg", "-y", "-i", str(input_path), "-vn",
                    "-c:a", CODEC_ARGS[codec], "-ar", "48000"]
            if codec != "wav":
                args += ["-b:a", f"{bitrate}k"]
            args.append(str(out_path))
            log(f"extracting audio with {codec} at {bitrate} kb/s")
            rc, _stdout, stderr = run_process(args, workdir, cancel_event, timeout, log)
            if rc != 0:
                raise AdapterError(
                    "ffmpeg failed to extract audio",
                    code="ffmpeg_error",
                    stderr_tail=stderr.decode("utf-8", "replace")[-800:],
                )
            return AdapterResult(
                outputs=[OutputFile(
                    path=out_path, suffix=f".{ext}", kind="audio",
                    content_type=CONTENT_TYPES[codec], label="extracted_audio",
                    name=f"{input_path.stem}-audio.{ext}",
                )],
                metadata={"codec": codec, "bitrate_kbps": bitrate},
            )

        if operation == "concat":
            extra = extra_inputs or {}
            main = extra.get("main")
            intro = extra.get("intro")
            if main is None:
                raise AdapterError("concat requires the main composition", code="input_missing")
            main_meta = self.probe(main)
            has_audio = any(s["type"] == "audio" for s in main_meta["streams"])
            out_path = workdir / "final.mp4"
            if intro is not None:
                filter_complex = (
                    "[0:v]scale=1920:1080,fps=30,setsar=1[v0];"
                    "[1:v]scale=1920:1080,fps=30,setsar=1[v1];"
                    "[v0][v1]concat=n=2:v=1:a=0[v]"
                )
                args = ["ffmpeg", "-y", "-i", str(intro), "-i", str(main),
                        "-filter_complex", filter_complex, "-map", "[v]"]
                if has_audio:
                    args += ["-map", "1:a"]
            else:
                args = ["ffmpeg", "-y", "-i", str(main)]
                if any(s["type"] == "video" for s in main_meta["streams"]):
                    args += ["-vf", "scale=1920:1080,fps=30,setsar=1"]
                if has_audio:
                    args += ["-map", "0:a:0?"]
            args += ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p"]
            if has_audio:
                args += ["-c:a", "aac", "-b:a", "128k"]
            args += ["-movflags", "+faststart", str(out_path)]
            log("concatenating intro and narration" if intro else "assembling final video")
            rc, _stdout, stderr = run_process(args, workdir, cancel_event, timeout, log)
            if rc != 0:
                raise AdapterError(
                    "ffmpeg failed to concatenate the final video",
                    code="ffmpeg_error",
                    stderr_tail=stderr.decode("utf-8", "replace")[-800:],
                )
            return AdapterResult(
                outputs=[OutputFile(
                    path=out_path, suffix=".mp4", kind="video",
                    content_type="video/mp4", label="final_video",
                )],
                metadata={"intro": intro is not None, "duration_s": self.probe(out_path)["duration_s"]},
            )

        if operation == "validate":
            if input_path is None:
                raise AdapterError("validate requires an input file", code="input_missing")
            metadata = self.probe(input_path)
            rc, _stdout, stderr = run_process(
                ["ffmpeg", "-v", "error", "-i", str(input_path), "-f", "null", "-"],
                workdir, cancel_event, timeout, log,
            )
            problems = [
                line for line in stderr.decode("utf-8", "replace").splitlines()
                if "error" in line.lower() or "invalid" in line.lower()
            ]
            valid = bool(
                rc == 0 and not problems
                and metadata.get("duration_s") and metadata["duration_s"] > 0
                and metadata.get("streams")
            )
            report = {
                "valid": valid,
                "checked_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "duration_s": metadata.get("duration_s"),
                "streams": metadata.get("streams", []),
                "decode_returncode": rc,
                "problems": problems[:10],
            }
            report_path = workdir / "validation.json"
            report_path.write_text(json.dumps(report, indent=2))
            if not valid:
                raise AdapterError(
                    "final output failed validation",
                    code="validation_failed",
                    stderr_tail="; ".join(problems)[:600],
                )
            return AdapterResult(
                outputs=[OutputFile(
                    path=report_path, suffix=".json", kind="document",
                    content_type="application/json", label="validation_report",
                )],
                metadata=report,
            )

        raise AdapterError(f"unsupported operation: {operation}", code="unsupported_operation")

    def health(self) -> tuple[str, str]:
        versions = []
        for tool in ("ffmpeg", "ffprobe"):
            rc, out, err = run_process([tool, "-version"], Path("."), None, 15, None)
            if rc != 0:
                return "error", f"{tool} unavailable"
            versions.append(out.decode("utf-8", "replace").splitlines()[0])
        return "ok", " | ".join(versions)
