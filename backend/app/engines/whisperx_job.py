"""WhisperX transcription job entry point (executed in a subprocess).

Usage: python -m app.engines.whisperx_job <input> <workdir> <model_path> <language> <model_name>

WhisperX transcription runs with the pre-provisioned CTranslate2 model. Word
timestamps use WhisperX's wav2vec2 alignment when the language aligner is
available; otherwise attention-based word timestamps from faster-whisper are
used and the fallback is recorded in the output metadata.
"""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path


def ts(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _transcribe_with_whisperx(input_path: Path, model_path: Path, lang: str | None) -> dict:
    """WhisperX path: transcription + optional wav2vec2 alignment."""
    import whisperx

    audio = whisperx.load_audio(str(input_path))
    model = whisperx.load_model(str(model_path), device="cpu", compute_type="int8", language=lang)
    result = model.transcribe(audio, language=lang) if lang else model.transcribe(audio)
    words: list[dict] = []
    aligner = "faster-whisper-attention"
    aligner_error = None
    try:
        model_a, metadata = whisperx.load_align_model(language_code=result.get("language") or lang or "ar",
                                                      device="cpu")
        aligned = whisperx.align(result.get("segments") or [], model_a, metadata, audio, "cpu")
        for segment in aligned.get("segments", []):
            for word in segment.get("words") or []:
                words.append({
                    "start": round(float(word.get("start", 0)), 3),
                    "end": round(float(word.get("end", 0)), 3),
                    "word": (word.get("word") or "").strip(),
                })
        aligner = f"wav2vec2:{result.get('language') or lang or 'ar'}"
    except Exception as exc:  # noqa: BLE001 - aligner unavailable offline
        aligner_error = traceback.format_exception_only(type(exc), exc)[-1].strip()[:300]
        words = _attention_words(input_path, model_path, lang)
    return {
        "audio": audio,
        "result": result,
        "words": words,
        "aligner": aligner,
        "aligner_error": aligner_error,
    }


def _attention_words(input_path: Path, model_path: Path, lang: str | None) -> list[dict]:
    """Attention-based word timestamps straight from faster-whisper (beam 5)."""
    from faster_whisper import WhisperModel

    fallback = WhisperModel(str(model_path), device="cpu", compute_type="int8", local_files_only=True)
    fallback_segments, _info = fallback.transcribe(
        str(input_path), language=lang, word_timestamps=True, beam_size=5,
        condition_on_previous_text=False,
    )
    words: list[dict] = []
    for segment in fallback_segments:
        for word in segment.words or []:
            entry = {
                "start": round(float(word.start), 3), "end": round(float(word.end), 3),
                "word": (word.word or "").strip(),
            }
            probability = getattr(word, "probability", None)
            if probability is not None:
                entry["probability"] = round(float(probability), 3)
            words.append(entry)
    return words


def _transcribe_with_faster_whisper(input_path: Path, model_path: Path, lang: str | None) -> dict:
    """faster-whisper-only path (WhisperX module unavailable in this environment).

    Honest metadata: aligner is attention-based; no wav2vec2 alignment claim.
    """
    from faster_whisper import WhisperModel

    model = WhisperModel(str(model_path), device="cpu", compute_type="int8", local_files_only=True)
    segments_iter, info = model.transcribe(
        str(input_path), language=lang, word_timestamps=True, beam_size=5,
        condition_on_previous_text=False,
    )
    segments = []
    words: list[dict] = []
    for segment in segments_iter:
        segments.append({
            "start": round(float(segment.start), 3), "end": round(float(segment.end), 3),
            "text": (segment.text or "").strip(),
        })
        for word in segment.words or []:
            entry = {
                "start": round(float(word.start), 3), "end": round(float(word.end), 3),
                "word": (word.word or "").strip(),
            }
            probability = getattr(word, "probability", None)
            if probability is not None:
                entry["probability"] = round(float(probability), 3)
            words.append(entry)
    detected = info.language if getattr(info, "language", None) else (lang or "auto")
    return {
        "audio": None,
        "result": {"segments": segments, "language": detected},
        "words": words,
        "aligner": "faster-whisper-attention",
        "aligner_error": "whisperx module not installed; attention timestamps used",
    }


def main() -> int:
    if len(sys.argv) < 6:
        print("usage: whisperx_job <input> <workdir> <model_path> <language> <model_name>", file=sys.stderr)
        return 2
    input_path = Path(sys.argv[1])
    workdir = Path(sys.argv[2])
    model_path = Path(sys.argv[3])
    language = sys.argv[4]
    model_name = sys.argv[5]
    workdir.mkdir(parents=True, exist_ok=True)

    lang = None if language in ("auto", "", "und") else language
    try:
        outcome = _transcribe_with_whisperx(input_path, model_path, lang)
        audio = outcome["audio"]
        result = outcome["result"]
        words = outcome["words"]
        aligner = outcome["aligner"]
        aligner_error = outcome["aligner_error"]
    except ImportError:
        outcome = _transcribe_with_faster_whisper(input_path, model_path, lang)
        audio = outcome["audio"]
        result = outcome["result"]
        words = outcome["words"]
        aligner = outcome["aligner"]
        aligner_error = outcome["aligner_error"]

    segments = [
        {"start": round(float(s.get("start", 0)), 3), "end": round(float(s.get("end", 0)), 3),
         "text": (s.get("text") or "").strip()}
        for s in (result.get("segments") or [])
    ]
    detected = result.get("language") or lang or "auto"
    duration_s = (round(float(audio.shape[0]) / 16000, 3)
                  if audio is not None else (segments[-1]["end"] if segments else 0.0))

    text = " ".join(s["text"] for s in segments)
    payload = {
        "engine": "WhisperX",
        "model": model_name,
        "language": detected,
        "duration_s": duration_s,
        "segments": segments,
        "words": words,
        "text": text,
        "aligner": aligner,
        "aligner_error": aligner_error,
    }
    (workdir / "transcript.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    (workdir / "transcript.srt").write_text("\n".join(
        f"{i}\n{ts(s['start'])} --> {ts(s['end'])}\n{s['text']}\n"
        for i, s in enumerate(segments, 1)
    ))
    print(json.dumps({
        "ok": True, "language": detected, "segments": len(segments),
        "words": len(words), "aligner": aligner,
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
