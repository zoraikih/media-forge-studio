from __future__ import annotations

import threading
from pathlib import Path

from app.engines.ffmpeg import FFmpegAdapter, parse_srt_captions
from app.engines.remotion import build_phrase_captions, build_scene_windows
from conftest import SAMPLE_VIDEO


def test_phrase_captions_are_punctuated_and_monotonic():
    words = [
        {"start": 0.0, "end": 0.4, "word": "دورة"}, {"start": 0.4, "end": 0.8, "word": "الماء"},
        {"start": 0.8, "end": 1.1, "word": "عملية"}, {"start": 1.1, "end": 1.5, "word": "طبيعية"},
        {"start": 1.5, "end": 1.9, "word": "مستمرة"}, {"start": 1.9, "end": 2.3, "word": "تحدث"},
        {"start": 2.3, "end": 2.7, "word": "في"}, {"start": 2.7, "end": 3.1, "word": "الطبيعة"},
        {"start": 3.1, "end": 3.5, "word": "تبدأ"}, {"start": 3.5, "end": 3.9, "word": "حين"},
        {"start": 3.9, "end": 4.3, "word": "يتبخر"}, {"start": 4.3, "end": 4.7, "word": "الماء"},
    ]
    captions = build_phrase_captions(words, {"max_words_per_phrase": 6, "max_phrase_seconds": 3.4})
    assert len(captions) >= 2
    assert all(captions[i]["start"] <= captions[i + 1]["start"] for i in range(len(captions) - 1))
    assert all(c["end"] >= c["start"] for c in captions)
    assert captions[-1]["text"].endswith(".")
    assert all(c["text"].endswith("،") for c in captions[:-1])


def test_scene_windows_follow_narration_cues():
    scenes = [
        {"id": "evaporation", "kind": "evaporation", "label": "التبخر", "cues": ["يتبخر"]},
        {"id": "condensation", "kind": "condensation", "label": "التكاثف", "cues": ["يتكثف"]},
        {"id": "precipitation", "kind": "precipitation", "label": "التساقط", "cues": ["مطر"]},
        {"id": "collection", "kind": "collection", "label": "التجميع", "cues": ["يعود"]},
    ]
    words = [
        {"start": 0.0, "end": 0.5, "word": "دورة"}, {"start": 0.5, "end": 1.0, "word": "الماء"},
        {"start": 1.0, "end": 1.5, "word": "يتبخر"}, {"start": 1.5, "end": 2.0, "word": "الماء"},
        {"start": 2.0, "end": 2.5, "word": "يتكثف"}, {"start": 2.5, "end": 3.0, "word": "بخار"},
        {"start": 3.0, "end": 3.5, "word": "مطر"}, {"start": 3.5, "end": 4.0, "word": "يسقط"},
        {"start": 4.0, "end": 4.5, "word": "يعود"}, {"start": 4.5, "end": 5.0, "word": "الماء"},
    ]
    windows = build_scene_windows(scenes, words, 5.0)
    assert [w["id"] for w in windows] == ["evaporation", "condensation", "precipitation", "collection"]
    assert windows[0]["start"] == 0.0
    assert windows[-1]["end"] == 5.0
    starts = [w["start"] for w in windows]
    assert starts == sorted(starts)
    assert all(w["start"] < w["end"] for w in windows)
    assert {w["timing_method"] for w in windows} == {"cue"}
    coverage = sum(w["end"] - w["start"] for w in windows) / 5.0
    assert coverage >= 0.85


def test_scene_windows_ignore_early_duplicate_cues():
    scenes = [
        {"id": "evaporation", "kind": "evaporation", "label": "التبخر", "cues": ["يتبخر"]},
        {"id": "condensation", "kind": "condensation", "label": "التكاثف", "cues": ["يتكثف"]},
        {"id": "precipitation", "kind": "precipitation", "label": "التساقط", "cues": ["يسقط"]},
        {"id": "collection", "kind": "collection", "label": "التجميع", "cues": ["يعود", "البحار"]},
    ]
    words = [
        {"start": 0.0, "end": 0.5, "word": "دورة"},
        {"start": 0.5, "end": 1.0, "word": "الماء"},
        {"start": 1.0, "end": 1.5, "word": "من"},
        {"start": 1.5, "end": 2.0, "word": "البحار"},  # early mention of the sea
        {"start": 2.0, "end": 2.5, "word": "يتبخر"},
        {"start": 2.5, "end": 3.0, "word": "يتكثف"},
        {"start": 3.0, "end": 3.5, "word": "يسقط"},
        {"start": 3.5, "end": 4.0, "word": "ويعود"},
        {"start": 4.0, "end": 4.5, "word": "الماء"},
    ]
    windows = build_scene_windows(scenes, words, 4.5)
    assert windows[0]["start"] == 0.0
    assert windows[1]["start"] == 2.5
    assert windows[2]["start"] == 3.0
    assert windows[3]["start"] == 3.5
    assert all(w["start"] < w["end"] for w in windows)
    assert windows[-1]["end"] == 4.5
    scenes = [{"id": "a", "kind": "generic", "label": "أ", "cues": ["كلمة-غير-موجودة"]},
               {"id": "b", "kind": "generic", "label": "ب", "cues": []}]
    words = [{"start": 0.0, "end": 1.0, "word": "نص"}]
    windows = build_scene_windows(scenes, words, 4.0)
    assert all(w["timing_method"] == "proportional" for w in windows)
    assert windows[0]["start"] == 0.0 and windows[-1]["end"] == 4.0


def test_concat_keeps_av_aligned_and_uses_export_profile(tmp_path):
    adapter = FFmpegAdapter()
    result = adapter.run("concat", {"fade_out_seconds": 0.5}, None, tmp_path,
                        threading.Event(), lambda _m: None,
                        extra_inputs={"intro": SAMPLE_VIDEO, "main": SAMPLE_VIDEO})
    probed = adapter.probe(result.outputs[0].path)
    video = next(s for s in probed["streams"] if s["type"] == "video")
    audio = next(s for s in probed["streams"] if s["type"] == "audio")
    assert abs(video["duration_s"] - audio["duration_s"]) <= 0.15
    assert result.metadata["crf"] == 18
    assert video["codec"] == "h264"
    assert video["pix_fmt"] == "yuv420p"
    assert (video["width"], video["height"]) == (1920, 1080)
    assert video["fps"] == "30/1"


def test_concat_without_intro_keeps_av_aligned(tmp_path):
    adapter = FFmpegAdapter()
    result = adapter.run("concat", {}, None, tmp_path, threading.Event(), lambda _m: None,
                        extra_inputs={"main": SAMPLE_VIDEO})
    probed = adapter.probe(result.outputs[0].path)
    video = next(s for s in probed["streams"] if s["type"] == "video")
    audio = next(s for s in probed["streams"] if s["type"] == "audio")
    assert abs(video["duration_s"] - audio["duration_s"]) <= 0.15
    assert result.metadata["intro_s"] == 0.0


def test_parse_srt_captions_reads_arabic_cues(tmp_path):
    srt = tmp_path / "c.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:02,000\nدورة الماء\n")
    captions = parse_srt_captions(srt)
    assert captions == [{"start": 0.0, "end": 2.0, "text": "دورة الماء"}]


def test_phrase_captions_use_the_punctuation_of_their_language():
    """O4 correction: an English cue must not end with an Arabic comma.

    The corrected caption_language gate catches Arabic script anywhere in an
    English caption, so the punctuation itself has to follow the language.
    """
    from app.engines.remotion import build_phrase_captions

    words = [
        {"start": 0.0, "end": 0.4, "word": "Water", "probability": 0.9},
        {"start": 0.4, "end": 0.8, "word": "evaporates", "probability": 0.9},
        {"start": 0.8, "end": 1.2, "word": "from", "probability": 0.9},
        {"start": 1.2, "end": 1.6, "word": "the", "probability": 0.9},
        {"start": 1.6, "end": 2.0, "word": "sea", "probability": 0.9},
        {"start": 2.0, "end": 2.4, "word": "again", "probability": 0.9},
        {"start": 2.4, "end": 2.8, "word": "today", "probability": 0.9},
    ]
    english = build_phrase_captions(words, {"language": "en", "max_words_per_phrase": 3})
    arabic = build_phrase_captions(words, {"language": "ar", "max_words_per_phrase": 3})
    assert all("،" not in c["text"] for c in english), english
    assert english[0]["text"].endswith(","), english[0]
    assert arabic[0]["text"].endswith("،"), arabic[0]
