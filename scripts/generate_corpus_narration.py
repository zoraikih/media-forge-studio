#!/usr/bin/env python3
"""Generate the regression-corpus narrations (5 domains, 2 languages).

Narration text is the input asset for the pipeline, exactly like a user upload.
It is synthesised with the platform TTS (z-ai) and resampled to 16 kHz mono so
it matches the narration format the workflow expects. Cue words for the scene
packs are part of each script, in order, so the cue-based scene windows are
exercised on every domain.

Usage: python scripts/generate_corpus_narration.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "validation" / "corpus" / "narration"
OUT.mkdir(parents=True, exist_ok=True)

# domain -> (language, narration). Narration may be a Path (reuse an existing
# file), a single string, or a list of sentences synthesised separately and
# joined with a fixed pause, which keeps pacing predictable (single-shot TTS
# on longer Arabic scripts produced either rushed or over-paused audio).
SCRIPTS = {
    "water_cycle": ("ar", ROOT / "validation" / "evidence" / "arabic_narration_16k.wav"),
    "photosynthesis": ("en", (
        "Photosynthesis is how a plant makes its own food. First, the leaf absorbs "
        "sunlight and turns it into energy. Then the plant takes in carbon dioxide and "
        "releases oxygen into the air. Finally, the leaf produces sugar that feeds the "
        "whole plant."
    )),
    "solar_system": ("ar", [
        "المجموعة الشمسية مجموعة من الكواكب تدور حول الشمس.",
        "الكواكب تتحرك في مدارات ثابتة بسبب جاذبية الشمس.",
        "الأرض تدور حول نفسها مرة واحدة كل يوم.",
        "هذا الدوران يسبب التعاقب بين الليل والنهار.",
    ]),
    "rock_cycle": ("en", (
        "The rock cycle describes how rocks change over millions of years. Deep "
        "underground, magma cools and hardens into solid rock. On the surface, wind and "
        "water break rocks into small pieces of sediment. Over time, layers of sediment "
        "press together and become new rock."
    )),
    "states_of_matter": ("ar", [
        "المادة توجد في الطبيعة في حالات مختلفة.",
        "في الحالة الصلبة تكون الجزيئات مرتبة في مواقع ثابتة.",
        "وفي الحالة الغازية تتحرك الجزيئات بحرية وتملأ الحيز.",
        "ومن الحرارة تتحول المادة من حالة إلى أخرى.",
    ]),
}

SENTENCE_GAP_SECONDS = 0.5


def synth(text: str, out: Path, language: str) -> None:
    """Synthesise one sentence.

    Arabic uses gTTS: the platform's TTS voice transcribes poorly in Arabic
    (measured: the small model returns hallucinated fragments), while gTTS
    output transcribes almost verbatim. English stays on the platform TTS,
    whose English output transcribes accurately.
    """
    if language == "ar":
        gtts = ROOT / "venvs" / "tts" / "bin" / "gtts-cli"
        mp3 = out.with_suffix(".mp3")
        subprocess.run([str(gtts), "--lang", "ar", "--output", str(mp3), text],
                       check=True, capture_output=True, text=True, timeout=180)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(mp3), "-ac", "1",
                       "-ar", "24000", str(out)], check=True, capture_output=True, text=True)
        mp3.unlink(missing_ok=True)
        return
    delay = 5.0
    last_error: subprocess.CalledProcessError | None = None
    for attempt in range(6):
        try:
            subprocess.run(
                ["z-ai", "tts", "--input", text, "--output", str(out)],
                check=True, capture_output=True, text=True, timeout=300)
            return
        except subprocess.CalledProcessError as exc:
            last_error = exc
            stderr = (exc.stderr or "")[-200:]
            if "429" not in stderr:
                raise
            print(f"  rate limited, retry in {delay:.0f} s ({attempt + 1}/6)")
            time.sleep(delay)
            delay = min(delay * 1.6, 45.0)
    raise RuntimeError(f"TTS failed after retries: {last_error}")


def join_sentences(sentences: list[str], out: Path, language: str) -> None:
    """Synthesise each sentence and join with a fixed silence, then resample."""
    parts: list[Path] = []
    for index, sentence in enumerate(sentences):
        if index:
            time.sleep(3.0)  # stay under the TTS service burst limit
        part = out.with_name(f"_{out.stem}_{index}.wav")
        synth(sentence, part, language)
        parts.append(part)
    silence = out.with_name(f"_{out.stem}_gap.wav")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
         "-i", f"anullsrc=r=24000:cl=mono", "-t", str(SENTENCE_GAP_SECONDS), str(silence)],
        check=True, capture_output=True, text=True)
    listing = out.with_name(f"_{out.stem}_list.txt")
    listing.write_text("".join(
        f"file '{p}'\n" + (f"file '{silence}'\n" if index < len(parts) - 1 else "")
        for index, p in enumerate(parts)))
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
         "-ac", "1", "-ar", "16000", str(out)],
        check=True, capture_output=True, text=True)
    for path in parts + [silence, listing]:
        path.unlink(missing_ok=True)


def duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, check=True)
    return round(float(out.stdout.strip()), 3)


def main() -> int:
    results = {}
    for domain, (language, text_or_path) in SCRIPTS.items():
        target = OUT / f"{domain}.wav"
        # Skip an already usable file: TTS is rate-limited, and a corpus asset
        # must not be silently regenerated between runs.
        if isinstance(text_or_path, (str, list)) and target.exists() and duration(target) > 5.0:
            text_value = text_or_path if isinstance(text_or_path, str) else " ".join(text_or_path)
            results[domain] = {
                "language": language, "seconds": duration(target),
                "bytes": target.stat().st_size,
                "source": "kept from a previous run (TTS, 16 kHz mono)", "text": text_value,
            }
            print(f"{domain:16s} {language}  {results[domain]['seconds']:6.3f} s  kept")
            continue
        if isinstance(text_or_path, Path):
            # Already a 16 kHz narration prepared for the water-cycle demo.
            raw = text_or_path.read_bytes()
            target.write_bytes(raw)
            source = "reused demo narration (TTS, 16 kHz)"
            text_value = None
        elif isinstance(text_or_path, list):
            join_sentences(text_or_path, target, language)
            source = ("gTTS" if language == "ar" else "z-ai TTS") + " per sentence + 0.5 s gap, 16 kHz mono"
            text_value = " ".join(text_or_path)
        else:
            raw_path = OUT / f"{domain}_raw.wav"
            synth(text_or_path, raw_path, language)
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", str(raw_path), "-ac", "1",
                 "-ar", "16000", str(target)],
                check=True, capture_output=True, text=True)
            raw_path.unlink()
            source = "z-ai TTS, resampled to 16 kHz mono"
            text_value = text_or_path
        results[domain] = {
            "language": language,
            "seconds": duration(target),
            "bytes": target.stat().st_size,
            "source": source,
            "text": text_value,
        }
        print(f"{domain:16s} {language}  {results[domain]['seconds']:6.3f} s  "
              f"{results[domain]['bytes']} bytes")
    (OUT / "manifest.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False))
    print(f"wrote {OUT / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
