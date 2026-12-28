"""Post-review orders O1-O3: scene packs, caption review, and new quality gates."""

from __future__ import annotations

import subprocess
import threading
from pathlib import Path

from app.engines.ffmpeg import FFmpegAdapter
from app.engines.remotion import apply_lexicon, build_phrase_captions
from app.services.planner import (
    DomainNotPlannedError, SCENE_PACKS, create_plan, resolve_scene_pack,
)
from conftest import ARABIC_AUDIO, SAMPLE_VIDEO, upload_asset

OUT_OF_SCOPE_PROMPTS = [
    "How to cook pasta perfectly",
    "فيديو تعليمي عن الطبخ",
    "Quantum computing introduction",
    "Football match highlights reel",
    "City timelapse montage",
]


# --- O1: scene pack registry and explicit refusal ----------------------------


def test_out_of_scope_prompts_are_refused_loudly():
    """O1 acceptance: 5 out-of-scope commands -> 5 explicit refusals, no templates."""
    asset = {"id": "asset-1", "original_name": "narration.wav"}
    refusals = 0
    for prompt in OUT_OF_SCOPE_PROMPTS:
        try:
            create_plan(prompt, asset, settings=None, use_ai=False, scene_pack_policy="refuse")
        except DomainNotPlannedError as exc:
            refusals += 1
            assert exc.code == "domain_not_planned"
            assert "water_cycle" in exc.details["registered_packs"]
    assert refusals == len(OUT_OF_SCOPE_PROMPTS)


def test_api_refuses_unknown_domain_and_persists_nothing(client):
    project = client.post("/api/v1/projects", json={"name": "Refusal Project"}).json()
    asset = upload_asset(client, project["id"], path=ARABIC_AUDIO, filename="narration.wav").json()
    response = client.post(
        f"/api/v1/projects/{project['id']}/workflows/plan",
        json={"prompt": "Make a video about deep sea creatures", "asset_id": asset["id"], "use_ai": False},
    )
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "domain_not_planned"
    assert "water_cycle" in error["details"]["registered_packs"]
    listed = client.get(f"/api/v1/projects/{project['id']}/jobs").json()
    assert listed == []


def test_registered_pack_plans_normally():
    from types import SimpleNamespace

    asset = SimpleNamespace(id="asset-1", original_name="narration.wav")
    plan = create_plan("Arabic water cycle explainer", asset, settings=None, use_ai=False)
    assert plan["scene_pack"] == {"id": "water_cycle", "version": SCENE_PACKS["water_cycle"]["version"]}
    assert {s["kind"] for s in plan["scenes"]} == {
        "evaporation", "condensation", "precipitation", "collection"}
    assert resolve_scene_pack("دورة المياه في الطبيعة") == "water_cycle"


def test_api_plans_registered_pack(client):
    project = client.post("/api/v1/projects", json={"name": "Pack Project"}).json()
    asset = upload_asset(client, project["id"], path=ARABIC_AUDIO, filename="narration.wav").json()
    response = client.post(
        f"/api/v1/projects/{project['id']}/workflows/plan",
        json={"prompt": "Create an Arabic educational video about the water cycle.",
              "asset_id": asset["id"], "use_ai": False},
    )
    assert response.status_code == 201, response.text
    assert response.json()["plan"]["scene_pack"]["id"] == "water_cycle"


# --- O2: lexicon corrections and caption review flagging ---------------------


def test_lexicon_corrects_known_asr_error_and_records_it():
    words = [
        {"start": 2.0, "end": 2.4, "word": "صحب", "probability": 0.55},
        {"start": 2.4, "end": 2.8, "word": "الماء", "probability": 0.93},
    ]
    corrected, corrections = apply_lexicon(words, SCENE_PACKS["water_cycle"]["captions_policy"]["lexicon"])
    assert [w["word"] for w in corrected] == ["سحب", "الماء"]
    assert corrections == [{"index": 0, "from": "صحب", "to": "سحب",
                            "start": 2.0, "end": 2.4}]


def test_captions_carry_confidence_and_review_flag():
    words = [
        {"start": 0.0, "end": 0.4, "word": "دورة", "probability": 0.95},
        {"start": 0.4, "end": 0.8, "word": "الماء", "probability": 0.40},
        {"start": 0.8, "end": 1.2, "word": "عملية", "probability": 0.90},
        {"start": 1.2, "end": 1.6, "word": "طبيعية", "probability": 0.55},
    ]
    captions = build_phrase_captions(words, {"max_words_per_phrase": 6,
                                             "max_phrase_seconds": 3.4,
                                             "review_threshold": 0.72})
    assert len(captions) == 1
    caption = captions[0]
    assert caption["confidence"] == 0.7
    assert caption["needs_review"] is True


def test_high_confidence_captions_are_not_flagged():
    words = [
        {"start": 0.0, "end": 0.4, "word": "دورة", "probability": 0.98},
        {"start": 0.4, "end": 0.8, "word": "الماء", "probability": 0.95},
        {"start": 0.8, "end": 1.2, "word": "عملية", "probability": 0.97},
        {"start": 1.2, "end": 1.6, "word": "طبيعية", "probability": 0.96},
    ]
    captions = build_phrase_captions(words, {"max_words_per_phrase": 6,
                                             "max_phrase_seconds": 3.4,
                                             "review_threshold": 0.72})
    assert captions[0]["needs_review"] is False


def test_transcription_records_word_probability(tmp_path):
    """The real transcriber must expose per-word confidence for O2."""
    import json
    import sys

    from app.engines.whisperx_job import main

    sys.argv = [
        "whisperx_job",
        "/home/z/my-project/media-forge/validation/evidence/arabic_narration_16k.wav",
        str(tmp_path),
        "/home/z/my-project/media-forge/models/faster-whisper-small",
        "ar", "small",
    ]
    assert main() == 0
    payload = json.loads((tmp_path / "transcript.json").read_text())
    assert payload["words"], "expected words"
    with_probability = [w for w in payload["words"] if w.get("probability") is not None]
    assert len(with_probability) >= len(payload["words"]) * 0.9
    assert all(0.0 <= w["probability"] <= 1.0 for w in with_probability)


# --- O3: loudness gate and ledger -------------------------------------------


QUALITY_WITH_LOUDNESS = {
    "captions_min": 1, "min_video_bitrate_bps": 0, "av_tolerance_seconds": 0.15,
    "required_scenes": [], "width": 1920, "height": 1080, "fps": 30,
    "codecs": {"video": "h264", "audio": "aac"},
    "loudness_target_lufs": -23.0, "loudness_tolerance_lufs": 3.0,
    "true_peak_max_dbtp": -1.0,
}


def test_loudness_gate_rejects_a_loud_mix(tmp_path):
    loud = tmp_path / "loud.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=30",
         "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "5",
         "-af", "volume=-30dB",
         "-c:v", "libx264", "-crf", "28", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(loud)],
        check=True, capture_output=True,
    )
    adapter = FFmpegAdapter()
    result = adapter.run("validate", {"quality": QUALITY_WITH_LOUDNESS, "scenes": []},
                         loud, tmp_path, threading.Event(), lambda _m: None)
    failed = {c["check"] for c in result.metadata["checks"] if not c["ok"]}
    assert "loudness_ebu_r128" in failed
    detail = next(c["detail"] for c in result.metadata["checks"]
                  if c["check"] == "loudness_ebu_r128")
    assert "LUFS" in detail


def test_loudnorm_concat_hits_ebu_r128_target(tmp_path):
    adapter = FFmpegAdapter()
    result = adapter.run(
        "concat",
        {"loudnorm": {"target_lufs": -23.0, "true_peak_dbtp": -1.5, "lra": 11}},
        None, tmp_path, threading.Event(), lambda _m: None,
        extra_inputs={"main": SAMPLE_VIDEO},
    )
    loudness = result.metadata["loudness"]
    assert loudness["measured"] is True
    assert abs(loudness["integrated_lufs"] - (-23.0)) <= 2.0
    assert loudness["true_peak_dbfs"] <= -1.0


def test_render_metadata_gates_reject_legacy_artifacts(tmp_path):
    captions = tmp_path / "captions.srt"
    captions.write_text("1\n00:00:00,000 --> 00:00:04,000\nدورة الماء\n")
    legacy = tmp_path / "captions_scenes.json"
    legacy.write_text('{"timing_method": "whisperx-attention-words", "captions": [], "scenes": []}')
    adapter = FFmpegAdapter()
    result = adapter.run("validate",
                         {"quality": {"captions_min": 1, "min_video_bitrate_bps": 0,
                                      "width": 1920, "height": 1080, "fps": 30,
                                      "codecs": {"video": "h264", "audio": "aac"}},
                          "scenes": []},
                         SAMPLE_VIDEO, tmp_path, threading.Event(), lambda _m: None,
                         extra_inputs={"captions": captions, "captions_scenes": legacy})
    failed = {c["check"] for c in result.metadata["checks"] if not c["ok"]}
    assert {"render_time_recorded", "render_determinism", "caption_confidence_recorded"} <= failed


def test_probe_job_records_runtime_seconds(client, project_id):
    asset = upload_asset(client, project_id).json()
    job = client.post(
        f"/api/v1/projects/{project_id}/jobs", json={"kind": "probe", "asset_id": asset["id"]}
    ).json()
    from conftest import wait_for_state

    finished = wait_for_state(client, job["id"])
    assert finished["state"] == "completed"
    assert isinstance(finished["result"]["runtime_seconds"], (int, float))
    assert finished["result"]["runtime_seconds"] > 0


# --- O4 exit criterion: five registered domains, two languages --------------

CORPUS_EXPECTATIONS = {
    "water_cycle": ("ar", {"evaporation", "condensation", "precipitation", "collection"}, 6),
    "photosynthesis": ("en", {"light_absorption", "gas_exchange"}, 5),
    "solar_system": ("ar", {"orbit", "rotation"}, 5),
    "rock_cycle": ("en", {"magma_cooling", "sediment_layering"}, 5),
    "states_of_matter": ("ar", {"solid_lattice", "gas_expansion"}, 5),
}

CORPUS_PROMPTS = {
    "water_cycle": "Create an Arabic educational video about the water cycle",
    "photosynthesis": "Create a video about photosynthesis",
    "solar_system": "أنشئ فيديو عن المجموعة الشمسية",
    "rock_cycle": "Create a video about the rock cycle",
    "states_of_matter": "أنشئ فيديو عن حالات المادة",
}


def test_all_corpus_packs_plan_in_their_own_language_and_scenes():
    """Five domains, two languages: the pack, not the prompt, owns the language."""
    from types import SimpleNamespace

    from app.services.planner import SCENE_KINDS

    languages = set()
    for pack_id, (language, kinds, captions_min) in CORPUS_EXPECTATIONS.items():
        asset = SimpleNamespace(id=f"asset-{pack_id}", original_name="narration.wav")
        plan = create_plan(CORPUS_PROMPTS[pack_id], asset, settings=None, use_ai=False)
        assert plan["scene_pack"]["id"] == pack_id
        assert plan["language"] == language
        languages.add(language)
        assert {s["kind"] for s in plan["scenes"]} == kinds
        assert {s["kind"] for s in plan["scenes"]} <= SCENE_KINDS
        assert plan["quality"]["caption_language"] == language
        assert plan["quality"]["captions_min"] == captions_min
        assert plan["quality"]["required_scenes"] == sorted(kinds) or \
            set(plan["quality"]["required_scenes"]) == kinds
        transcribe = next(n for n in plan["nodes"] if n["id"] == "transcribe")
        assert transcribe["params"]["language"] == language
    assert languages == {"ar", "en"}


def test_registered_pack_count_is_exactly_five():
    assert sorted(SCENE_PACKS) == [
        "photosynthesis", "rock_cycle", "solar_system", "states_of_matter", "water_cycle"]
    assert sorted({p["captions_policy"]["language"] for p in SCENE_PACKS.values()}) == ["ar", "en"]
