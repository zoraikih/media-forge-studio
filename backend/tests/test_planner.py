from __future__ import annotations

from types import SimpleNamespace

from app.services.planner import build_plan, create_plan, detect_language, include_intro, validate_plan


def test_template_plan_is_complete_and_valid():
    asset = SimpleNamespace(id="asset-1", original_name="narration.wav")
    plan = build_plan("Create an Arabic video about the water cycle", asset)
    errors = validate_plan(plan)
    assert errors == []
    ops = [node["op"] for node in plan["nodes"]]
    for required in ("probe", "extract_audio", "transcribe", "render_narrated", "render_intro", "concat", "validate"):
        assert required in ops
    ids = {node["id"] for node in plan["nodes"]}
    assert ids == {"probe", "extract_audio", "transcribe", "render_intro", "render_narrated", "concat", "validate"}
    transcribe = next(n for n in plan["nodes"] if n["id"] == "transcribe")
    assert transcribe["inputs"] == {"asset": "@extract_audio.0"}
    assert {s["label"] for s in plan["scenes"]} == {"التبخر", "التكاثف", "التساقط", "التجميع"}
    assert plan["scene_source"] == "canonical"


def test_language_detection_and_intro_exclusion():
    assert detect_language("Make an Arabic explainer") == "ar"
    assert detect_language("Make an English explainer") == "auto"
    assert include_intro("Make a video without an intro") is False
    plan = build_plan("Make a video without an intro", SimpleNamespace(id="a", original_name="x.wav"))
    assert all(node["id"] != "render_intro" for node in plan["nodes"])
    concat = next(n for n in plan["nodes"] if n["id"] == "concat")
    assert "intro" not in concat["inputs"]


def test_invalid_plan_is_rejected():
    bad = {"version": 1, "template": "narrated_video",
           "nodes": [{"id": "x", "op": "rm_rf", "depends_on": ["ghost"], "inputs": {}}]}
    errors = validate_plan(bad)
    assert any("unsupported operation" in e for e in errors)
    assert any("unknown dependency" in e for e in errors)
    assert any("missing required" in e for e in errors)


def test_create_plan_records_template_source_without_llm():
    asset = SimpleNamespace(id="asset-1", original_name="narration.wav")
    plan = create_plan("Create an Arabic explainer", asset, use_ai=False, settings=None)
    assert plan["planner"]["source"] == "planner"
    assert plan["language"] == "ar"
