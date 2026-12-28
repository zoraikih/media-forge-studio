"""FFmpeg / FFprobe adapter (real execution, no shell).

Operations:
- probe: structured media metadata (ffprobe)
- extract_audio: audio extraction to AAC/MP3/PCM
- concat: concatenate an optional intro and the main composition with an
  explicit A/V alignment policy (narration delayed by the intro, audio padded to
  the video length, intentional fade-out) and a CRF 18 export profile
- validate: ffprobe + full decode + Phase 2 quality gates (scenes, captions,
  Arabic text, A/V consistency, export profile, frame variation, integrity)
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
import threading
from pathlib import Path
from typing import Callable

from PIL import Image, ImageChops, ImageStat

from .base import AdapterError, AdapterResult, EngineAdapter, OutputFile, run_process

CODEC_ARGS = {"aac": "aac", "mp3": "libmp3lame", "wav": "pcm_s16le"}
EXTENSIONS = {"aac": "m4a", "mp3": "mp3", "wav": "wav"}
CONTENT_TYPES = {"aac": "audio/mp4", "mp3": "audio/mpeg", "wav": "audio/wav"}
ARABIC = re.compile(r"[\u0600-\u06FF]")
LATIN = re.compile(r"[A-Za-z]{2,}")
# Script expected per caption language (O4 correction: the gate used to assert
# "Arabic present" unconditionally, which is wrong for any non-Arabic artifact).
SCRIPT_PATTERNS = {"ar": ARABIC, "en": LATIN}
LOUDNESS_I = re.compile(r"I:\s*(-?\d+\.?\d*)\s+LUFS")
LOUDNESS_PEAK = re.compile(r"Peak:\s*(-?\d+\.?\d*)\s+dBFS")


def measure_loudness(path: Path, timeout: int = 180) -> dict:
    """Measure EBU R128 integrated loudness (LUFS) and true peak (dBFS).

    Uses the ebur128 filter; values are measured, never estimated. Returns
    {"integrated_lufs": float|None, "true_peak_dbfs": float|None}.
    """
    rc, _stdout, stderr = run_process(
        ["ffmpeg", "-nostats", "-i", str(path), "-filter_complex", "ebur128=peak=true",
         "-f", "null", "-"],
        Path(path).parent, None, timeout, None,
    )
    text = stderr.decode("utf-8", "replace")
    integrated = PEAK = None
    matches_i = LOUDNESS_I.findall(text)
    matches_p = LOUDNESS_PEAK.findall(text)
    if matches_i:
        integrated = float(matches_i[-1])
    if matches_p:
        PEAK = float(matches_p[-1])
    return {
        "measured": rc == 0 and integrated is not None,
        "integrated_lufs": integrated,
        "true_peak_dbfs": PEAK,
    }


def parse_srt_captions(path: Path) -> list[dict]:
    def stamp(value: str) -> float:
        value = value.strip().replace(",", ".")
        hours, minutes, rest = value.split(":")
        return int(hours) * 3600 + int(minutes) * 60 + float(rest)

    captions: list[dict] = []
    for block in path.read_text(errors="replace").replace("\r\n", "\n").split("\n\n"):
        lines = [line for line in block.splitlines() if line.strip()]
        if len(lines) >= 3 and "-->" in lines[1]:
            try:
                start_raw, end_raw = lines[1].split("-->")
                captions.append({"start": round(stamp(start_raw), 3),
                                 "end": round(stamp(end_raw), 3),
                                 "text": " ".join(lines[2:]).strip()})
            except (ValueError, IndexError):
                continue
    return [c for c in captions if c["end"] > c["start"]]


class FFmpegAdapter(EngineAdapter):
    name = "ffmpeg"
    capabilities = {
        "probe": {"description": "Inspect media metadata with ffprobe", "params": {}},
        "extract_audio": {
            "description": "Extract the audio track from a media file",
            "params": {"codec": {"enum": ["aac", "mp3", "wav"], "default": "aac"},
                       "bitrate_kbps": {"min": 64, "max": 320, "default": 192}},
        },
        "concat": {"description": "Concatenate an optional intro and the main video with A/V alignment"},
        "validate": {"description": "ffprobe + full decode + quality gates"},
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
            "bitrate": int(fmt["bit_rate"]) if fmt.get("bit_rate") else None,
            "streams": [
                {"type": s.get("codec_type"), "codec": s.get("codec_name"),
                 "profile": s.get("profile"), "width": s.get("width"), "height": s.get("height"),
                 "fps": s.get("r_frame_rate"), "sample_rate": s.get("sample_rate"),
                 "channels": s.get("channels"), "pix_fmt": s.get("pix_fmt"),
                 "bitrate": int(s.get("bit_rate", 0)) if s.get("bit_rate") else None,
                 "duration_s": float(s["duration"]) if s.get("duration") else None}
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
            export = params.get("export") or {}
            crf = int(export.get("crf", 18))
            preset = str(export.get("preset", "medium"))
            fade = float(params.get("fade_out_seconds", export.get("fade_out_seconds", 0.5)))
            main_meta = self.probe(main)
            audio_stream = next((s for s in main_meta["streams"] if s["type"] == "audio"), None)
            intro_meta = self.probe(intro) if intro is not None else None
            intro_duration = float(intro_meta["duration_s"]) if intro_meta and intro_meta.get("duration_s") else 0.0
            main_duration = float(main_meta["duration_s"]) if main_meta.get("duration_s") else 0.0
            total = round(intro_duration + main_duration, 3)
            out_path = workdir / "final.mp4"

            video_filter = "[0:v]scale=1920:1080,fps=30,setsar=1[v0]"
            if intro is not None:
                video_filter = ("[0:v]scale=1920:1080,fps=30,setsar=1[v0];"
                                "[1:v]scale=1920:1080,fps=30,setsar=1[v1];"
                                "[v0][v1]concat=n=2:v=1:a=0[v]")
                inputs = ["-i", str(intro), "-i", str(main)]
                audio_index = 1
            else:
                video_filter = "[0:v]scale=1920:1080,fps=30,setsar=1[v]"
                inputs = ["-i", str(main)]
                audio_index = 0
            loudnorm_cfg = params.get("loudnorm") or {}
            fade_start = max(total - fade, 0.0)
            final_label = "[v]"
            if fade > 0:
                video_filter += f";[v]fade=t=out:st={fade_start:.3f}:d={fade:.3f}[fv]"
                final_label = "[fv]"
            filter_complex = video_filter
            maps = ["-map", final_label]
            if audio_stream is not None:
                delay_ms = int(round(intro_duration * 1000))
                channels = int(audio_stream.get("channels") or 1)
                audio_chain = ""
                if delay_ms:
                    audio_chain = f"adelay={delay_ms}" + ("" if channels <= 1 else f"|{delay_ms}" * (channels - 1))
                if loudnorm_cfg:
                    target = float(loudnorm_cfg.get("target_lufs", -23.0))
                    true_peak = float(loudnorm_cfg.get("true_peak_dbtp", -1.5))
                    lra = float(loudnorm_cfg.get("lra", 11))
                    audio_chain += ("," if audio_chain else "") + \
                        f"loudnorm=I={target:g}:TP={true_peak:g}:LRA={lra:g}"
                parts = [p for p in [audio_chain, "apad",
                                     f"afade=t=out:st={fade_start:.3f}:d={fade:.3f}" if fade > 0 else ""] if p]
                audio_filter = f"[{audio_index}:a]" + ",".join(parts) + "[fa]"
                filter_complex = video_filter + ";" + audio_filter
                maps += ["-map", "[fa]", "-shortest"]
            args = ["ffmpeg", "-y", *inputs, "-filter_complex", filter_complex, *maps]
            args += ["-c:v", "libx264", "-preset", preset, "-crf", str(crf),
                     "-profile:v", "high", "-level", "4.0", "-pix_fmt", "yuv420p"]
            if audio_stream is not None:
                args += ["-c:a", "aac", "-b:a", f"{int(export.get('audio_bitrate_kbps', 160))}k", "-ar", "48000"]
            args += ["-movflags", "+faststart", str(out_path)]

            log(f"assembling final video (intro {intro_duration:.1f}s, fade {fade:.1f}s, crf {crf}, "
                f"loudnorm={'on' if loudnorm_cfg else 'off'})")
            rc, _stdout, stderr = run_process(args, workdir, cancel_event, timeout, log)
            if rc != 0:
                raise AdapterError(
                    "ffmpeg failed to assemble the final video",
                    code="ffmpeg_error",
                    stderr_tail=stderr.decode("utf-8", "replace")[-1000:],
                )
            final_meta = self.probe(out_path)
            v = next((s for s in final_meta["streams"] if s["type"] == "video"), {})
            a = next((s for s in final_meta["streams"] if s["type"] == "audio"), {})
            metadata = {
                "intro_s": intro_duration, "main_s": main_duration,
                "fade_out_s": fade, "crf": crf, "preset": preset,
                "video_duration_s": v.get("duration_s"),
                "audio_duration_s": a.get("duration_s"),
                "av_diff_s": round((v.get("duration_s") or 0) - (a.get("duration_s") or 0), 3),
                "video_bitrate": v.get("bitrate"),
                "loudnorm": bool(loudnorm_cfg),
            }
            if audio_stream is not None:
                # O3: measured loudness of the delivered artifact (EBU R128).
                metadata["loudness"] = measure_loudness(out_path)
            return AdapterResult(
                outputs=[OutputFile(
                    path=out_path, suffix=".mp4", kind="video",
                    content_type="video/mp4", label="final_video",
                )],
                metadata=metadata,
            )

        if operation == "validate":
            if input_path is None:
                raise AdapterError("validate requires an input file", code="input_missing")
            captions_path = (extra_inputs or {}).get("captions")
            scenes_json_path = (extra_inputs or {}).get("captions_scenes")
            quality = params.get("quality") or {}
            scenes = params.get("scenes") or []
            if scenes_json_path and scenes_json_path.exists():
                try:
                    timed = json.loads(scenes_json_path.read_text()).get("scenes") or []
                    if timed:
                        scenes = timed
                except (OSError, json.JSONDecodeError):
                    pass
            tolerance = float(quality.get("av_tolerance_seconds", 0.15))
            min_bitrate = int(quality.get("min_video_bitrate_bps", 1_000_000))
            captions_min = int(quality.get("captions_min", 1))
            required_scenes = list(quality.get("required_scenes") or [])
            expected = {"width": int(quality.get("width", 1920)), "height": int(quality.get("height", 1080)),
                        "fps": int(quality.get("fps", 30)),
                        "video_codec": (quality.get("codecs") or {}).get("video", "h264"),
                        "audio_codec": (quality.get("codecs") or {}).get("audio", "aac")}

            meta = self.probe(input_path)
            video = next((s for s in meta["streams"] if s["type"] == "video"), {})
            audio = next((s for s in meta["streams"] if s["type"] == "audio"), {})
            checks: list[dict] = []

            def check(name: str, ok: bool, detail: str = "") -> None:
                checks.append({"check": name, "ok": bool(ok), "detail": detail})

            check("video_stream", bool(video), video.get("codec", "missing"))
            check("audio_stream", bool(audio), audio.get("codec", "missing"))
            check("video_codec", video.get("codec") == expected["video_codec"], str(video.get("codec")))
            check("audio_codec", audio.get("codec") == expected["audio_codec"], str(audio.get("codec")))
            check("resolution", (video.get("width"), video.get("height")) == (expected["width"], expected["height"]),
                  f"{video.get('width')}x{video.get('height')}")
            check("fps", video.get("fps") == f"{expected['fps']}/1", str(video.get("fps")))
            check("pix_fmt", video.get("pix_fmt") == "yuv420p", str(video.get("pix_fmt")))
            check("video_bitrate", (video.get("bitrate") or 0) >= min_bitrate,
                  f"{video.get('bitrate')} bps (min {min_bitrate})")

            rc, _stdout, stderr = run_process(
                ["ffmpeg", "-v", "error", "-i", str(input_path), "-f", "null", "-"],
                workdir, cancel_event, timeout, log,
            )
            problems = [line for line in stderr.decode("utf-8", "replace").splitlines()
                        if "error" in line.lower() or "invalid" in line.lower()]
            check("full_decode", rc == 0 and not problems, f"rc {rc}, problems {problems[:3]}")

            dv = float(video.get("duration_s") or meta.get("duration_s") or 0)
            da = float(audio.get("duration_s") or 0)
            av_ok = bool(audio) and abs(dv - da) <= tolerance and da >= dv - tolerance and dv <= da + tolerance
            check("av_duration_alignment", av_ok, f"video {dv:.3f}s, audio {da:.3f}s, tolerance {tolerance}s")

            captions = parse_srt_captions(captions_path) if captions_path and captions_path.exists() else []
            monotonic = all(captions[i]["start"] <= captions[i + 1]["start"] + 0.01 for i in range(len(captions) - 1))
            within = bool(captions) and all(-0.1 <= c["start"] and c["end"] <= dv + 0.15 for c in captions)
            check("caption_count", len(captions) >= captions_min, f"{len(captions)} cues (min {captions_min})")
            check("caption_timing", monotonic and within, f"monotonic={monotonic}, within_duration={within}")
            # O4 correction: the gate is language-aware. The profile declares the
            # caption language (default "ar" for legacy callers); an "en" artifact
            # must carry Latin captions and must not contain Arabic script.
            caption_language = str(quality.get("caption_language", "ar") or "ar")
            expected_script = SCRIPT_PATTERNS.get(caption_language, ARABIC)
            other_language = "en" if caption_language == "ar" else "ar"
            other_script = SCRIPT_PATTERNS[other_language]
            has_expected = any(expected_script.search(c["text"]) for c in captions)
            has_other = any(other_script.search(c["text"]) for c in captions)
            script_ok = has_expected and (caption_language != "en" or not has_other)
            check("caption_language", script_ok,
                  f"expected={caption_language}, cues={len(captions)}, "
                  f"{caption_language}_present={has_expected}, {other_language}_present={has_other}")

            # --- Post-review gates (O2/O3). Render-metadata gates apply only to
            # artifacts produced by the corrected pipeline (captions_scenes JSON
            # present); legacy artifacts keep the original gate set.
            render_payload: dict | None = None
            if scenes_json_path and scenes_json_path.exists():
                try:
                    render_payload = json.loads(scenes_json_path.read_text())
                except (OSError, json.JSONDecodeError):
                    render_payload = None
            if render_payload is not None:
                render_seconds = render_payload.get("render_seconds")
                check("render_time_recorded",
                      isinstance(render_seconds, (int, float)) and render_seconds > 0,
                      f"render_seconds={render_seconds}")
                determinism = render_payload.get("determinism") or {}
                check("render_determinism",
                      bool(determinism.get("checked")) and bool(determinism.get("frames_equal")),
                      f"checked={determinism.get('checked')}, frames_equal={determinism.get('frames_equal')}")
                review = render_payload.get("review") or {}
                json_captions = render_payload.get("captions") or []
                confidences = [c.get("confidence") for c in json_captions]
                flagged = [c for c in json_captions if "needs_review" in c]
                check("caption_confidence_recorded",
                      bool(review) and bool(json_captions)
                      and all(c is not None for c in confidences)
                      and len(flagged) == len(json_captions),
                      f"threshold={review.get('threshold')}, captions={len(json_captions)}, "
                      f"needs_review_count={sum(1 for c in json_captions if c.get('needs_review'))}")
            else:
                check("render_time_recorded", True, "not applicable (no render metadata)")
                check("render_determinism", True, "not applicable (no render metadata)")
                check("caption_confidence_recorded", True, "not applicable (no render metadata)")

            scene_kinds = {s.get("kind") for s in scenes}
            required_ok = set(required_scenes) <= scene_kinds
            scene_in_bounds = bool(scenes) and all(
                -0.1 <= float(s.get("start", 0)) and float(s.get("end", 0)) <= da + 0.2 for s in scenes)
            coverage = 0.0
            if scenes and da > 0:
                coverage = sum(max(0.0, float(s.get("end", 0)) - float(s.get("start", 0))) for s in scenes) / da
            check("required_scenes", required_ok, f"kinds={sorted(scene_kinds)}, required={required_scenes}")
            check("scene_timing", scene_in_bounds and coverage >= 0.85,
                  f"coverage={coverage:.2f}, in_bounds={scene_in_bounds}")

            # Visual variation: distinct frames at four fractions + caption area rendering.
            frame_checks = self._frame_checks(input_path, workdir, dv, captions)
            check("frame_variation", frame_checks["max_diff"] >= 2.0,
                  f"max mean abs diff {frame_checks['max_diff']}")
            check("caption_rendering", frame_checks["caption_stddev"] >= 4.0,
                  f"caption-area stddev {frame_checks['caption_stddev']}")

            font_ok = self._caption_font_available(caption_language)
            check("caption_font", font_ok,
                  f"{caption_language} caption font available" if font_ok
                  else f"no caption font for {caption_language}")

            # O3: loudness gate. Measured always when audio exists; enforced only
            # when the quality profile declares a target (EBU R128 reference).
            if audio:
                loudness = measure_loudness(input_path)
                target = quality.get("loudness_target_lufs")
                if target is not None:
                    tolerance_lufs = float(quality.get("loudness_tolerance_lufs", 3.0))
                    peak_max = float(quality.get("true_peak_max_dbtp", -1.0))
                    loud_ok = (loudness["measured"]
                               and abs(loudness["integrated_lufs"] - float(target)) <= tolerance_lufs
                               and (loudness["true_peak_dbfs"] is None
                                    or loudness["true_peak_dbfs"] <= peak_max))
                    check("loudness_ebu_r128", loud_ok,
                          f"I={loudness['integrated_lufs']} LUFS (target {target} ± {tolerance_lufs}), "
                          f"peak={loudness['true_peak_dbfs']} dBFS (max {peak_max})")
                else:
                    check("loudness_ebu_r128", loudness["measured"],
                          f"measured I={loudness['integrated_lufs']} LUFS, "
                          f"peak={loudness['true_peak_dbfs']} dBFS (no target configured)")
            else:
                check("loudness_ebu_r128", True, "not applicable (no audio stream)")

            digest = hashlib.sha256(input_path.read_bytes()).hexdigest()
            check("artifact_integrity", input_path.stat().st_size > 0,
                  f"{input_path.stat().st_size} bytes, sha256 {digest[:16]}...")

            valid = all(c["ok"] for c in checks)
            report = {
                "valid": valid,
                "checked_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "duration_s": dv,
                "audio_duration_s": da,
                "video_bitrate": video.get("bitrate"),
                "captions": len(captions),
                "scenes": [s.get("id") for s in scenes],
                "coverage": round(coverage, 3),
                "checks": checks,
            }
            report_path = workdir / "validation.json"
            report_path.write_text(json.dumps(report, indent=2))
            return AdapterResult(
                outputs=[OutputFile(
                    path=report_path, suffix=".json", kind="document",
                    content_type="application/json", label="validation_report",
                )],
                metadata=report,
            )

        raise AdapterError(f"unsupported operation: {operation}", code="unsupported_operation")

    def _frame_checks(self, video: Path, workdir: Path, duration: float, captions: list[dict]) -> dict:
        frames: list[Image.Image] = []
        for index, fraction in enumerate((0.15, 0.35, 0.55, 0.75)):
            out = workdir / f"qa_frame_{index}.png"
            run_process(["ffmpeg", "-y", "-ss", str(max(duration * fraction, 0)), "-i", str(video),
                         "-frames:v", "1", str(out)], workdir, None, 60, None)
            if out.exists():
                frames.append(Image.open(out).convert("RGB").resize((160, 90)))
        diffs = []
        for i in range(len(frames)):
            for j in range(i + 1, len(frames)):
                diffs.append(sum(ImageStat.Stat(ImageChops.difference(frames[i], frames[j])).mean) / 3)
        caption_stddev = 0.0
        if captions:
            mid = (captions[0]["start"] + captions[0]["end"]) / 2
            out = workdir / "qa_caption.png"
            run_process(["ffmpeg", "-y", "-ss", str(mid), "-i", str(video), "-frames:v", "1", str(out)],
                        workdir, None, 60, None)
            if out.exists():
                image = Image.open(out).convert("RGB")
                crop = image.crop((0, int(image.height * 0.72), image.width, image.height)).resize((160, 45))
                caption_stddev = max(ImageStat.Stat(crop).stddev)
        return {"max_diff": round(max(diffs), 3) if diffs else 0.0,
                "caption_stddev": round(caption_stddev, 3)}

    @staticmethod
    def _caption_font_available(language: str = "ar") -> bool:
        """Is a font that covers the caption script actually installed?

        `fc-match` returns the family it resolved, so an unavailable family
        falls back to the default and the comparison fails. Arabic and Latin
        both resolve on DejaVu Sans; Noto Naskh/Sans Arabic are preferred for
        Arabic when present.
        """
        candidates = ("Noto Naskh Arabic", "Noto Sans Arabic", "DejaVu Sans") \
            if str(language).startswith("ar") else ("DejaVu Sans",)
        try:
            import subprocess

            for family in candidates:
                out = subprocess.run(["fc-match", "-f", "%{family}", family],
                                     capture_output=True, text=True, timeout=15)
                if out.returncode == 0 and family in out.stdout:
                    return True
            return False
        except Exception:  # noqa: BLE001
            return False

    def _arabic_font_available() -> bool:
        """Backward-compatible alias for the Arabic case."""
        return FFmpegAdapter._caption_font_available("ar")

    def health(self) -> tuple[str, str]:
        versions = []
        for tool in ("ffmpeg", "ffprobe"):
            rc, out, err = run_process([tool, "-version"], Path("."), None, 15, None)
            if rc != 0:
                return "error", f"{tool} unavailable"
            versions.append(out.decode("utf-8", "replace").splitlines()[0])
        return "ok", " | ".join(versions)
