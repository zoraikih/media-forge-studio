"""Remotion adapter: captioned narration video and Three.js intro rendering.

The adapter writes explicit props (never model-supplied code) and invokes the
Remotion CLI inside the self-contained Node project. Captions are phrase-level
and built from WhisperX word timestamps; scene windows are derived from Arabic
narration cues with a recorded proportional fallback.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Callable

from ..core.config import Settings
from .base import AdapterError, AdapterResult, EngineAdapter, OutputFile, run_process
from .ffmpeg import FFmpegAdapter

ALLOWED_COMPOSITIONS = {"WaterCycleIntro", "SolarSystemScene", "ThreeValidation",
                        "MaterialScene", "ParticlesScene"}
ARABIC = re.compile(r"[\u0600-\u06FF]")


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


def parse_transcript(path: Path) -> dict:
    payload = json.loads(path.read_text(errors="replace"))
    words = payload.get("words") or []
    clean = []
    for word in words:
        try:
            entry = {"start": float(word["start"]), "end": float(word["end"]),
                     "word": str(word.get("word", "")).strip()}
            probability = word.get("probability")
            if probability is not None:
                try:
                    entry["probability"] = float(probability)
                except (TypeError, ValueError):
                    pass
            clean.append(entry)
        except (KeyError, TypeError, ValueError):
            continue
    return {"words": clean, "language": payload.get("language"), "text": payload.get("text", "")}


def apply_lexicon(words: list[dict], lexicon: dict | None) -> tuple[list[dict], list[dict]]:
    """Apply the domain spelling lexicon word-by-word (O2).

    Returns (words, corrections). Every correction is recorded with the original
    word and its position; nothing is changed silently.
    """
    if not lexicon:
        return words, []
    corrected: list[dict] = []
    corrections: list[dict] = []
    for index, word in enumerate(words):
        original = word.get("word", "")
        replacement = lexicon.get(original)
        if replacement and replacement != original:
            corrections.append({
                "index": index, "from": original, "to": replacement,
                "start": word.get("start"), "end": word.get("end"),
            })
            corrected.append({**word, "word": replacement})
        else:
            corrected.append(word)
    return corrected, corrections


def build_phrase_captions(words: list[dict], policy: dict) -> list[dict]:
    max_words = int(policy.get("max_words_per_phrase", 6))
    max_seconds = float(policy.get("max_phrase_seconds", 3.4))
    threshold = policy.get("review_threshold")
    # Punctuation follows the caption language: an English cue that ends with an
    # Arabic comma is a defect the caption_language gate now catches.
    language = str(policy.get("language", "ar") or "ar")
    separator = "\u060c" if language.startswith("ar") else ","
    groups: list[list[dict]] = []
    current: list[dict] = []
    for word in words:
        if current and (len(current) >= max_words or word["start"] - current[0]["start"] > max_seconds):
            groups.append(current)
            current = []
        current.append(word)
    if current:
        groups.append(current)
    captions: list[dict] = []
    for index, group in enumerate(groups):
        text = " ".join(w["word"] for w in group).strip()
        text = re.sub(r"[،.,؛:!؟?]+$", "", text).strip()
        if not text:
            continue
        punctuation = "." if index == len(groups) - 1 else separator
        probabilities = [w.get("probability") for w in group if w.get("probability") is not None]
        confidence = round(sum(probabilities) / len(probabilities), 3) if probabilities else None
        caption = {
            "start": round(group[0]["start"], 3),
            "end": round(group[-1]["end"], 3),
            "text": f"{text}{punctuation}",
        }
        if confidence is not None:
            caption["confidence"] = confidence
            caption["needs_review"] = bool(
                threshold is not None and confidence < float(threshold)
            )
        captions.append(caption)
    return captions


def build_scene_windows(scenes: list[dict], words: list[dict], duration: float) -> list[dict]:
    if not scenes:
        return []
    starts: list[float] = []
    methods: list[str] = []
    search_from = 0
    for scene in scenes:
        start = None
        for index in range(search_from, len(words)):
            word = words[index]
            if any(cue and cue in word["word"] for cue in scene.get("cues", [])):
                start = word["start"]
                search_from = index + 1
                break
        if start is None:
            start = duration * len(starts) / max(len(scenes), 1)
            methods.append("proportional")
        else:
            methods.append("cue")
        starts.append(max(0.0, min(float(start), max(duration - 0.5, 0.0))))

    starts[0] = 0.0
    for i in range(1, len(starts)):
        if starts[i] <= starts[i - 1]:
            starts[i] = min(duration - 0.1, starts[i - 1] + 0.5)
    windows = []
    for index, scene in enumerate(scenes):
        end = duration if index == len(scenes) - 1 else starts[index + 1]
        windows.append({**scene, "start": round(starts[index], 3), "end": round(max(end, starts[index] + 0.3), 3),
                        "timing_method": methods[index]})
    windows[-1]["end"] = round(duration, 3)
    return windows


class RemotionAdapter(EngineAdapter):
    name = "remotion"
    capabilities = {
        "render_narrated": {"description": "Render a captioned narration video with educational scenes"},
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
            scenes = params.get("scenes") or []
            if not scenes:
                errors.append("at least one scene is required")
            for scene in scenes:
                if not str(scene.get("label", "")).strip():
                    errors.append("every scene needs a label")
            return errors
        if operation == "render_intro":
            composition = params.get("composition", "WaterCycleIntro")
            if composition not in ALLOWED_COMPOSITIONS:
                return [f"composition must be one of: {', '.join(sorted(ALLOWED_COMPOSITIONS))}"]
            return []
        return [f"unsupported operation: {operation}"]

    def _determinism_probe(self, props_path: Path, workdir: Path,
                           cancel_event: threading.Event, timeout: int) -> dict:
        """Render the same still frame twice and compare bytes (O3/O6).

        Cheap (two PNG stills, no full re-render) and honest: a mismatch means
        the composition is not deterministic and is recorded as such.
        """
        hashes = []
        for attempt in (1, 2):
            still = workdir / f"determinism_{attempt}.png"
            args = ["npx", "remotion", "still", "src/index.ts", "NarrationVideo", str(still),
                    f"--props={props_path}", "--frame=90"]
            rc, _stdout, stderr = run_process(args, self.project_dir, cancel_event, max(timeout, 180), None)
            if rc != 0 or not still.exists():
                return {"frames_equal": False, "checked": False,
                        "detail": f"still render failed (attempt {attempt})",
                        "stderr_tail": stderr.decode("utf-8", "replace")[-300:]}
            hashes.append(hashlib.sha256(still.read_bytes()).hexdigest())
        return {"frames_equal": hashes[0] == hashes[1], "checked": True,
                "frame": 90, "sha256_1": hashes[0][:16], "sha256_2": hashes[1][:16]}

    def _ensure_project(self) -> None:
        if not self.project_dir.exists():
            raise AdapterError(f"Remotion project not found at {self.project_dir}", code="engine_unavailable")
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
            extras = extra_inputs or {}
            srt_path = extras.get("srt")
            transcript_path = extras.get("transcript")
            if srt_path is None and transcript_path is None:
                raise AdapterError("render_narrated requires subtitles or a transcript", code="input_missing")

            transcript = parse_transcript(transcript_path) if transcript_path and transcript_path.exists() else {}
            words = transcript.get("words", [])
            policy = params.get("captions_policy") or {"max_words_per_phrase": 6, "max_phrase_seconds": 3.4}
            duration = self._duration(input_path)
            if words:
                words, lexicon_corrections = apply_lexicon(words, policy.get("lexicon"))
                captions = build_phrase_captions(words, policy)
                timing_method = "whisperx-attention-words"
            else:
                lexicon_corrections = []
                captions = parse_srt(srt_path) if srt_path else []
                timing_method = "segment-srt-fallback"
            if not captions:
                raise AdapterError("no usable captions were produced", code="input_invalid")
            scene_defs = params.get("scenes") or [{"id": "main", "kind": "generic", "label": params.get("title", ""), "cues": []}]
            scenes = build_scene_windows(scene_defs, words, duration)

            review_threshold = policy.get("review_threshold")
            needs_review = [
                {"index": index, "start": c["start"], "end": c["end"], "text": c["text"],
                 "confidence": c.get("confidence")}
                for index, c in enumerate(captions)
                if c.get("needs_review")
            ]

            media_name = f"{input_path.stem}{input_path.suffix or '.wav'}"
            destination = self.project_dir / "public" / "media" / media_name
            if not destination.exists():
                shutil.copyfile(input_path, destination)
            title = str(params.get("title", "Narrated video"))[:160]
            language = params.get("language", "auto")
            props = {
                "title": title, "language": language, "audioFile": f"media/{media_name}",
                "captions": captions, "scenes": scenes, "durationSeconds": round(duration, 3),
                "width": 1920, "height": 1080, "fps": 30,
            }
            props_path = workdir / "props.json"
            props_path.write_text(json.dumps(props, ensure_ascii=False))
            out_path = workdir / "narrated.mp4"
            args = ["npx", "remotion", "render", "src/index.ts", "NarrationVideo", str(out_path),
                    f"--props={props_path}", "--codec=h264", "--crf=18", "--x264-preset=medium",
                    "--pixel-format=yuv420p", "--gl=swangle", "--concurrency=2"]
            log(f"rendering narrated video: {len(captions)} captions, {len(scenes)} scenes, {duration:.1f}s audio")
            render_started = time.monotonic()
            rc, _stdout, stderr = run_process(args, self.project_dir, cancel_event, timeout, log)
            if rc != 0:
                raise AdapterError("Remotion failed to render the narrated video", code="render_failed",
                                   stderr_tail=stderr.decode("utf-8", "replace")[-1000:])
            render_seconds = round(time.monotonic() - render_started, 3)

            # O3/O6 determinism probe: render one still frame twice with identical
            # props and compare bytes. Chromium rendering is deterministic for a
            # fixed frame when fonts are local; a mismatch is recorded, never hidden.
            determinism = self._determinism_probe(props_path, workdir, cancel_event, timeout)

            captions_srt = workdir / "captions.srt"
            captions_srt.write_text("\n".join(
                f"{i}\n{_ts(c['start'])} --> {_ts(c['end'])}\n{c['text']}\n"
                for i, c in enumerate(captions, 1)
            ))
            scenes_json = workdir / "captions_scenes.json"
            scenes_json.write_text(json.dumps({
                "timing_method": timing_method, "words": len(words), "audio_duration_s": duration,
                "captions": captions, "scenes": scenes,
                "render_seconds": render_seconds,
                "determinism": determinism,
                "review": {
                    "threshold": review_threshold,
                    "needs_review": needs_review,
                    "reviewed_by": None,
                },
                "lexicon_corrections": lexicon_corrections,
            }, indent=2, ensure_ascii=False))
            return AdapterResult(
                outputs=[
                    OutputFile(path=out_path, suffix=".mp4", kind="video",
                               content_type="video/mp4", label="narrated_video"),
                    OutputFile(path=captions_srt, suffix=".srt", kind="subtitle",
                               content_type="application/x-subrip", label="phrase_captions"),
                    OutputFile(path=scenes_json, suffix=".json", kind="document",
                               content_type="application/json", label="captions_scenes"),
                ],
                metadata={"title": title, "language": language, "duration_s": duration,
                          "captions": len(captions), "scenes": [s["id"] for s in scenes],
                          "timing_method": timing_method, "crf": 18,
                          "render_seconds": render_seconds,
                          "needs_review": len(needs_review),
                          "lexicon_corrections": len(lexicon_corrections),
                          "determinism_frames_equal": determinism["frames_equal"]},
            )

        if operation == "render_intro":
            composition = params.get("composition", "WaterCycleIntro")
            out_path = workdir / "intro.mp4"
            args = ["npx", "remotion", "render", "src/index.ts", composition, str(out_path),
                    "--codec=h264", "--crf=18", "--x264-preset=medium", "--pixel-format=yuv420p",
                    "--gl=swangle", "--concurrency=2"]
            log(f"rendering intro: {composition}")
            rc, _stdout, stderr = run_process(args, self.project_dir, cancel_event, timeout, log)
            if rc != 0:
                raise AdapterError("Remotion failed to render the intro", code="render_failed",
                                   stderr_tail=stderr.decode("utf-8", "replace")[-1000:])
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


def _ts(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"
