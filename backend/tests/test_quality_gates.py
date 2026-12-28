from __future__ import annotations

import subprocess
import threading
from pathlib import Path

import pytest

from app.engines.ffmpeg import FFmpegAdapter

ORIGINAL_VIDEO = Path(__file__).resolve().parents[2] / "evidence" / "phase2_correction" / "original" / "final_video.mp4"
ORIGINAL_SRT = Path(__file__).resolve().parents[2] / "evidence" / "phase2_correction" / "original" / "final_transcript.srt"
QUALITY = {
    "captions_min": 6, "min_video_bitrate_bps": 500_000, "av_tolerance_seconds": 0.15,
    "required_scenes": [], "width": 1920, "height": 1080, "fps": 30,
    "codecs": {"video": "h264", "audio": "aac"},
}


def _good_captions(tmp_path: Path, duration: float = 5.0) -> Path:
    path = tmp_path / "captions.srt"
    path.write_text(
        "1\n00:00:00,000 --> 00:00:00,800\nدورة الماء عملية طبيعية.\n\n"
        "2\n00:00:00,800 --> 00:00:01,600\nيتبخر الماء من البحار.\n\n"
        "3\n00:00:01,600 --> 00:00:02,400\nيتكثف بخار الماء في السماء.\n\n"
        "4\n00:00:02,400 --> 00:00:03,200\nيسقط المطر على الأرض.\n\n"
        "5\n00:00:03,200 --> 00:00:04,000\nيعود الماء إلى البحار.\n\n"
        "6\n00:00:04,000 --> 00:00:05,000\nهذه نهاية دورة الماء.\n"
    )
    return path


def test_quality_gate_rejects_the_original_defective_video(tmp_path):
    """Regression: the original 125 kb/s static card with a 3 s A/V gap must fail."""
    adapter = FFmpegAdapter()
    result = adapter.run("validate", {"quality": QUALITY, "scenes": []},
                         ORIGINAL_VIDEO, tmp_path, threading.Event(), lambda _m: None,
                         extra_inputs={"captions": ORIGINAL_SRT})
    assert result.metadata["valid"] is False
    failed = {c["check"] for c in result.metadata["checks"] if not c["ok"]}
    assert {"caption_count", "av_duration_alignment", "video_bitrate",
            "frame_variation", "scene_timing"} <= failed


def test_quality_gate_rejects_a_static_card(tmp_path):
    static = tmp_path / "static.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=0x164A63:s=1920x1080:d=5",
         "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "5",
         "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", str(static)],
        check=True, capture_output=True,
    )
    captions = _good_captions(tmp_path)
    adapter = FFmpegAdapter()
    result = adapter.run("validate", {"quality": QUALITY,
                                      "scenes": [{"id": "main", "kind": "generic", "start": 0, "end": 5.0}]},
                         static, tmp_path, threading.Event(), lambda _m: None,
                         extra_inputs={"captions": captions})
    assert result.metadata["valid"] is False
    failed = {c["check"] for c in result.metadata["checks"] if not c["ok"]}
    assert "frame_variation" in failed


def test_quality_gate_rejects_av_mismatch(tmp_path):
    mismatch = tmp_path / "mismatch.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=30",
         "-f", "lavfi", "-t", "3", "-i", "sine=frequency=440:sample_rate=48000",
         "-t", "5", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-map", "0:v", "-map", "1:a", str(mismatch)],
        check=True, capture_output=True,
    )
    captions = _good_captions(tmp_path)
    adapter = FFmpegAdapter()
    result = adapter.run("validate", {"quality": QUALITY,
                                      "scenes": [{"id": "main", "kind": "generic", "start": 0, "end": 5.0}]},
                         mismatch, tmp_path, threading.Event(), lambda _m: None,
                         extra_inputs={"captions": captions})
    assert result.metadata["valid"] is False
    failed = {c["check"] for c in result.metadata["checks"] if not c["ok"]}
    assert "av_duration_alignment" in failed


def test_quality_gate_rejects_missing_captions(tmp_path):
    from conftest import SAMPLE_VIDEO

    captions = tmp_path / "captions.srt"
    captions.write_text("")
    adapter = FFmpegAdapter()
    result = adapter.run("validate", {"quality": QUALITY,
                                      "scenes": [{"id": "main", "kind": "generic", "start": 0, "end": 5.0}]},
                         SAMPLE_VIDEO, tmp_path, threading.Event(), lambda _m: None,
                         extra_inputs={"captions": captions})
    assert result.metadata["valid"] is False
    failed = {c["check"] for c in result.metadata["checks"] if not c["ok"]}
    assert {"caption_count", "caption_language"} <= failed


def test_quality_gate_caption_language_is_declared_by_the_profile(tmp_path):
    """O4 correction: the gate follows the declared caption language.

    Arabic captions satisfy an "ar" profile and fail an "en" one; Latin
    captions satisfy an "en" profile. The old gate asserted "Arabic present"
    unconditionally, which could not express a bilingual product.
    """
    from conftest import SAMPLE_VIDEO

    arabic = tmp_path / "ar.srt"
    arabic.write_text(
        "1\n00:00:00,000 --> 00:00:02,000\nيتبخر الماء من البحر\n\n"
        "2\n00:00:02,000 --> 00:00:04,000\nيتكثف بخار الماء في السماء\n\n"
        "3\n00:00:04,000 --> 00:00:06,000\nيسقط المطر على الأرض\n\n"
        "4\n00:00:06,000 --> 00:00:08,000\nيعود الماء إلى البحار\n"
    )
    english = tmp_path / "en.srt"
    english.write_text(
        "1\n00:00:00,000 --> 00:00:02,000\nWater evaporates from the sea\n\n"
        "2\n00:00:02,000 --> 00:00:04,000\nVapour condenses into clouds\n\n"
        "3\n00:00:04,000 --> 00:00:06,000\nRain falls on the land\n\n"
        "4\n00:00:06,000 --> 00:00:08,000\nWater returns to the sea\n"
    )
    adapter = FFmpegAdapter()
    scenes = [{"id": "main", "kind": "generic", "start": 0, "end": 8.0}]

    def gate(captions_path, language):
        quality = {**QUALITY, "caption_language": language, "required_scenes": ["generic"]}
        result = adapter.run("validate", {"quality": quality, "scenes": scenes}, SAMPLE_VIDEO,
                             tmp_path, threading.Event(), lambda _m: None,
                             extra_inputs={"captions": captions_path})
        return {c["check"]: c["ok"] for c in result.metadata["checks"]}

    assert gate(arabic, "ar")["caption_language"] is True
    assert gate(english, "en")["caption_language"] is True
    assert gate(arabic, "en")["caption_language"] is False
    assert gate(english, "ar")["caption_language"] is False


def test_quality_gate_caption_font_follows_the_language(tmp_path):
    from conftest import SAMPLE_VIDEO

    adapter = FFmpegAdapter()
    result = adapter.run(
        "validate", {"quality": {**QUALITY, "caption_language": "en", "required_scenes": ["generic"]},
                     "scenes": [{"id": "main", "kind": "generic", "start": 0, "end": 8.0}]},
        SAMPLE_VIDEO, tmp_path, threading.Event(), lambda _m: None,
        extra_inputs={"captions": _good_captions(tmp_path)})
    checks = {c["check"]: c for c in result.metadata["checks"]}
    assert "caption_font" in checks
    assert "arabic_font" not in checks
    assert "arabic_captions" not in checks
