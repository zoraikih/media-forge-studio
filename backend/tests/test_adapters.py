from __future__ import annotations

import threading
from pathlib import Path

import pytest

from app.engines.base import AdapterError, JobCancelled, run_process
from app.engines.ffmpeg import FFmpegAdapter
from app.services.storage import LocalStorage, StorageError
from conftest import SAMPLE_VIDEO


def test_probe_reads_real_streams(tmp_path):
    adapter = FFmpegAdapter()
    metadata = adapter.probe(SAMPLE_VIDEO)
    assert metadata["duration_s"] == 5.0
    assert any(s["type"] == "video" and s["codec"] == "h264" for s in metadata["streams"])
    assert any(s["type"] == "audio" for s in metadata["streams"])


def test_extract_audio_runs_real_ffmpeg(tmp_path):
    adapter = FFmpegAdapter()
    result = adapter.run(
        "extract_audio",
        {"codec": "aac", "bitrate_kbps": 128},
        SAMPLE_VIDEO,
        tmp_path,
        threading.Event(),
        lambda _msg: None,
    )
    assert len(result.outputs) == 1
    output = result.outputs[0]
    assert output.path.exists()
    assert output.kind == "audio"
    probed = adapter.probe(output.path)
    assert any(s["type"] == "audio" for s in probed["streams"])


def test_validate_rejects_bad_params():
    adapter = FFmpegAdapter()
    errors = adapter.validate("extract_audio", {"codec": "ogg", "bitrate_kbps": 9999})
    assert any("codec" in e for e in errors)
    assert any("bitrate_kbps" in e for e in errors)
    assert adapter.validate("probe", {}) == []


def test_cancellation_event_stops_execution(tmp_path):
    adapter = FFmpegAdapter()
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(JobCancelled):
        adapter.run(
            "extract_audio", {"codec": "aac", "bitrate_kbps": 128},
            SAMPLE_VIDEO, tmp_path, cancel, lambda _msg: None,
        )


def test_run_process_timeout(tmp_path):
    with pytest.raises(AdapterError) as exc:
        run_process(["sleep", "5"], tmp_path, None, timeout=1)
    assert exc.value.code == "timeout"


def test_storage_rejects_path_traversal(tmp_path):
    storage = LocalStorage(tmp_path / "storage")
    with pytest.raises(StorageError):
        storage._resolve("../../etc/passwd")


def test_storage_saves_and_reads_content_addressed_file(tmp_path):
    storage = LocalStorage(tmp_path / "storage")
    source = tmp_path / "input.bin"
    source.write_bytes(b"media-forge-test-payload")
    stored = storage.save_file(source, ".bin")
    assert stored.key.startswith("assets/")
    assert len(stored.sha256) == 64
    assert storage.path_for(stored.key).read_bytes() == b"media-forge-test-payload"


def test_ffmpeg_validate_operation_produces_report(tmp_path):
    adapter = FFmpegAdapter()
    srt = tmp_path / "captions.srt"
    srt.write_text(
        "1\n00:00:00,000 --> 00:00:00,800\nدورة الماء عملية طبيعية.\n\n"
        "2\n00:00:00,800 --> 00:00:01,600\nيتبخر الماء من البحار.\n\n"
        "3\n00:00:01,600 --> 00:00:02,400\nيتكثف بخار الماء في السماء.\n\n"
        "4\n00:00:02,400 --> 00:00:03,200\nيسقط المطر على الأرض.\n\n"
        "5\n00:00:03,200 --> 00:00:04,000\nيعود الماء إلى البحار.\n\n"
        "6\n00:00:04,000 --> 00:00:05,000\nهذه نهاية دورة الماء.\n"
    )
    result = adapter.run("validate", {"scenes": [{"id": "main", "kind": "generic", "start": 0, "end": 5.0}]},
                        SAMPLE_VIDEO, tmp_path, threading.Event(), lambda _m: None,
                        extra_inputs={"captions": srt})
    assert result.metadata["valid"] is True, result.metadata["checks"]
    assert result.outputs[0].kind == "document"
    assert (tmp_path / "validation.json").exists()


def test_ffmpeg_concat_operation_combines_videos(tmp_path):
    adapter = FFmpegAdapter()
    result = adapter.run("concat", {}, None, tmp_path, threading.Event(), lambda _m: None,
                        extra_inputs={"intro": SAMPLE_VIDEO, "main": SAMPLE_VIDEO})
    assert len(result.outputs) == 1
    probed = adapter.probe(result.outputs[0].path)
    assert probed["duration_s"] >= 9.5
    assert any(s["type"] == "video" for s in probed["streams"])
    audio = next(s for s in probed["streams"] if s["type"] == "audio")
    assert abs(probed["duration_s"] - audio["duration_s"]) <= 0.15
    assert abs(result.metadata["av_diff_s"]) <= 0.15


def test_remotion_validation_rules():
    from app.core.config import get_settings
    from app.engines.remotion import RemotionAdapter

    adapter = RemotionAdapter(get_settings())
    assert adapter.validate("render_intro", {"composition": "EvilScene"})
    assert adapter.validate("render_narrated", {"title": "  "})
    assert adapter.validate("render_intro", {"composition": "SolarSystemScene"}) == []


def test_whisperx_validation_rules():
    from app.core.config import get_settings
    from app.engines.whisperx import WhisperXAdapter

    adapter = WhisperXAdapter(get_settings())
    assert adapter.validate("transcribe", {"model": "huge"})
    assert adapter.validate("transcribe", {"model": "base", "language": "ar"}) == []


def test_auto_editor_and_manim_validation_rules():
    from app.core.config import get_settings
    from app.engines.auto_editor import AutoEditorAdapter
    from app.engines.manim import ManimAdapter

    auto = AutoEditorAdapter(get_settings())
    assert auto.validate("auto_silence_cut", {"threshold_percent": 0})
    manim = ManimAdapter(get_settings())
    assert manim.validate("manim_render", {"scene": "EvilScene"})


def test_manim_adapter_renders_in_isolated_venv(tmp_path):
    from app.core.config import get_settings
    from app.engines.manim import ManimAdapter

    adapter = ManimAdapter(get_settings())
    result = adapter.run("manim_render", {"scene": "Phase0Scene", "quality": "l"},
                         None, tmp_path, threading.Event(), lambda _m: None)
    assert result.outputs[0].kind == "video"
    probed = adapter.probe(result.outputs[0].path)
    assert probed["duration_s"] >= 4.5


def test_auto_editor_adapter_cuts_silence(tmp_path):
    from app.core.config import get_settings
    from app.engines.auto_editor import AutoEditorAdapter

    source = Path(__file__).resolve().parents[2] / "validation" / "evidence" / "auto_editor_input.mp4"
    adapter = AutoEditorAdapter(get_settings())
    result = adapter.run("auto_silence_cut", {"threshold_percent": 4},
                         source, tmp_path, threading.Event(), lambda _m: None)
    assert result.outputs[0].kind == "video"
    probed = adapter.probe(result.outputs[0].path)
    assert probed["duration_s"] < 11.0  # 12 s input with 6 s of silence
    assert result.metadata["threshold_percent"] == 4
