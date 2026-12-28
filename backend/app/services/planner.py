"""Workflow planner: natural-language prompt -> validated structured plan.

The AI planner (z-ai) proposes the template, title, summary, language, scenes
and operation set. Everything is validated against an allowlist and the
dataflow graph is rebuilt canonically, so model output cannot introduce files,
operations or commands. A deterministic template planner is the fallback.

Phase 2 correction: scenes (with Arabic labels and narration cues), a
phrase-caption policy and an explicit export/quality profile are now part of
the plan. For water-cycle prompts the four educational stages are guaranteed.

Post-review (O1): scene content moved into a registered SCENE_PACKS catalog.
A prompt that matches no registered pack is refused loudly when the scene-pack
policy is "refuse" (product default) instead of being silently templated.
Post-review (O2): packs also carry a spelling lexicon and a caption review
threshold so low-confidence words are flagged for human review.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import tempfile
from pathlib import Path

from ..core.config import Settings
from ..core.errors import AppError
from ..db.models import Asset

log = logging.getLogger("mediaforge.planner")

ALLOWED_OPS = {"probe", "extract_audio", "concat", "validate", "transcribe",
               "render_narrated", "render_intro"}
REQUIRED_OPS = {"probe", "extract_audio", "transcribe", "render_narrated", "concat", "validate"}
SCENE_KINDS = {"evaporation", "condensation", "precipitation", "collection", "generic",
               "light_absorption", "gas_exchange", "orbit", "rotation", "magma_cooling",
               "sediment_layering", "solid_lattice", "gas_expansion"}
ARABIC = re.compile(r"[\u0600-\u06FF]")
ID_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9\-_]*$")


class DomainNotPlannedError(AppError):
    """Raised when a prompt matches no registered scene pack (fail-loud, O1)."""

    def __init__(self, prompt_head: str):
        super().__init__(
            "domain_not_planned",
            "No registered scene pack matches this request; refusing to "
            "produce a silent template. Register a scene pack or refine the prompt.",
            422,
            {
                "registered_packs": sorted(SCENE_PACKS),
                "policy": "refuse",
                "prompt_head": prompt_head[:120],
            },
        )


# --- Scene pack catalog (O1) -------------------------------------------------
# Each pack owns its canonical scenes, caption policy, spelling lexicon and
# quality profile. Packs are data, never code: a new domain is registered by
# adding an entry here, not by patching the planner.
WATER_CYCLE_SCENES = [
    {"id": "evaporation", "kind": "evaporation", "label": "التبخر", "cues": ["يتبخر"]},
    {"id": "condensation", "kind": "condensation", "label": "التكاثف", "cues": ["يتكثف", "سحب"]},
    {"id": "precipitation", "kind": "precipitation", "label": "التساقط", "cues": ["مطر", "يسقط"]},
    {"id": "collection", "kind": "collection", "label": "التجميع", "cues": ["يعود", "البحار"]},
]

# Known ASR misspellings for this domain (O2): word-level corrections applied
# before captions are built; every correction is recorded, never silent.
WATER_CYCLE_LEXICON = {
    "صحب": "سحب",
    "ألسحاب": "السحاب",
    "بخور": "بخار",
    "المطرر": "المطر",
}

# --- Regression-corpus packs (O4 exit criterion) ---------------------------
# Four more domains, registered as data so the pipeline can be proven on
# different content and languages. Each pack owns its scenes, cue words,
# caption language and quality profile. Lexicons start empty: an entry is added
# only from a measured ASR error, never guessed.
PHOTOSYNTHESIS_SCENES = [
    {"id": "light_absorption", "kind": "light_absorption", "label": "Light absorption", "cues": ["sunlight"]},
    {"id": "gas_exchange", "kind": "gas_exchange", "label": "Gas exchange", "cues": ["carbon"]},
]
SOLAR_SYSTEM_SCENES = [
    {"id": "orbit", "kind": "orbit", "label": "المدار", "cues": ["تدور"]},
    {"id": "rotation", "kind": "rotation", "label": "الدوران", "cues": ["نفسها"]},
]
ROCK_CYCLE_SCENES = [
    {"id": "magma_cooling", "kind": "magma_cooling", "label": "Magma cooling", "cues": ["magma"]},
    {"id": "sediment_layering", "kind": "sediment_layering", "label": "Sediment layering", "cues": ["sediment"]},
]
STATES_OF_MATTER_SCENES = [
    {"id": "solid_lattice", "kind": "solid_lattice", "label": "الحالة الصلبة", "cues": ["صلب"]},
    {"id": "gas_expansion", "kind": "gas_expansion", "label": "الحالة الغازية", "cues": ["غاز"]},
]

SCENE_PACKS: dict[str, dict] = {
    "water_cycle": {
        "pack_id": "water_cycle",
        "version": "1.1.0",
        "keywords": ("water cycle", "دورة الماء", "دورة المياه"),
        "title": "دورة الماء",
        "summary": "فيديو تعليمي عربي عن دورة الماء يعرض التبخر والتكاثف والتساقط والتجميع.",
        "scenes": WATER_CYCLE_SCENES,
        "captions_policy": {
            "max_words_per_phrase": 6,
            "max_phrase_seconds": 3.4,
            "language": "ar",
            "review_threshold": 0.72,
            "lexicon": WATER_CYCLE_LEXICON,
        },
        "export_profile": {"crf": 18, "preset": "medium", "profile": "high", "pix_fmt": "yuv420p",
                           "audio_bitrate_kbps": 160, "fade_out_seconds": 0.5},
        "quality_profile": {
            "required_scenes": ["evaporation", "condensation", "precipitation", "collection"],
            "captions_min": 6,
            "av_tolerance_seconds": 0.15,
            "min_video_bitrate_bps": 500_000,
            "width": 1920,
            "height": 1080,
            "fps": 30,
            "codecs": {"video": "h264", "audio": "aac"},
            "loudness_target_lufs": -23.0,
            "loudness_tolerance_lufs": 3.0,
            "true_peak_max_dbtp": -1.0,
            "caption_language": "ar",
        },
    },
    "photosynthesis": {
        "pack_id": "photosynthesis",
        "version": "1.0.0",
        "keywords": ("photosynthesis", "البناء الضوئي"),
        "title": "Photosynthesis",
        "summary": "An English explainer on how a leaf absorbs light, exchanges gases and produces sugar.",
        "scenes": PHOTOSYNTHESIS_SCENES,
        "captions_policy": {
            "max_words_per_phrase": 6,
            "max_phrase_seconds": 3.4,
            "language": "en",
            "review_threshold": 0.72,
            "lexicon": {},
        },
        "export_profile": {"crf": 18, "preset": "medium", "profile": "high", "pix_fmt": "yuv420p",
                           "audio_bitrate_kbps": 160, "fade_out_seconds": 0.5},
        "quality_profile": {
            "required_scenes": ["light_absorption", "gas_exchange"],
            "captions_min": 5,
            "av_tolerance_seconds": 0.15,
            "min_video_bitrate_bps": 500_000,
            "width": 1920,
            "height": 1080,
            "fps": 30,
            "codecs": {"video": "h264", "audio": "aac"},
            "loudness_target_lufs": -23.0,
            "loudness_tolerance_lufs": 3.0,
            "true_peak_max_dbtp": -1.0,
            "caption_language": "en",
        },
    },
    "solar_system": {
        "pack_id": "solar_system",
        "version": "1.0.0",
        "keywords": ("solar system", "المجموعة الشمسية", "النظام الشمسي"),
        "title": "المجموعة الشمسية",
        "summary": "فيديو تعليمي عربي عن المدارات والدوران في المجموعة الشمسية.",
        "scenes": SOLAR_SYSTEM_SCENES,
        "captions_policy": {
            "max_words_per_phrase": 6,
            "max_phrase_seconds": 3.4,
            "language": "ar",
            "review_threshold": 0.72,
            "lexicon": {},
        },
        "export_profile": {"crf": 18, "preset": "medium", "profile": "high", "pix_fmt": "yuv420p",
                           "audio_bitrate_kbps": 160, "fade_out_seconds": 0.5},
        "quality_profile": {
            "required_scenes": ["orbit", "rotation"],
            "captions_min": 5,
            "av_tolerance_seconds": 0.15,
            "min_video_bitrate_bps": 500_000,
            "width": 1920,
            "height": 1080,
            "fps": 30,
            "codecs": {"video": "h264", "audio": "aac"},
            "loudness_target_lufs": -23.0,
            "loudness_tolerance_lufs": 3.0,
            "true_peak_max_dbtp": -1.0,
            "caption_language": "ar",
        },
    },
    "rock_cycle": {
        "pack_id": "rock_cycle",
        "version": "1.0.0",
        "keywords": ("rock cycle", "دورة الصخور"),
        "title": "The Rock Cycle",
        "summary": "An English explainer on magma cooling and sediment layering in the rock cycle.",
        "scenes": ROCK_CYCLE_SCENES,
        "captions_policy": {
            "max_words_per_phrase": 6,
            "max_phrase_seconds": 3.4,
            "language": "en",
            "review_threshold": 0.72,
            "lexicon": {},
        },
        "export_profile": {"crf": 18, "preset": "medium", "profile": "high", "pix_fmt": "yuv420p",
                           "audio_bitrate_kbps": 160, "fade_out_seconds": 0.5},
        "quality_profile": {
            "required_scenes": ["magma_cooling", "sediment_layering"],
            "captions_min": 5,
            "av_tolerance_seconds": 0.15,
            "min_video_bitrate_bps": 500_000,
            "width": 1920,
            "height": 1080,
            "fps": 30,
            "codecs": {"video": "h264", "audio": "aac"},
            "loudness_target_lufs": -23.0,
            "loudness_tolerance_lufs": 3.0,
            "true_peak_max_dbtp": -1.0,
            "caption_language": "en",
        },
    },
    "states_of_matter": {
        "pack_id": "states_of_matter",
        "version": "1.0.0",
        "keywords": ("states of matter", "حالات المادة"),
        "title": "حالات المادة",
        "summary": "فيديو تعليمي عربي عن الحالة الصلبة والحالة الغازية للمادة.",
        "scenes": STATES_OF_MATTER_SCENES,
        "captions_policy": {
            "max_words_per_phrase": 6,
            "max_phrase_seconds": 3.4,
            "language": "ar",
            "review_threshold": 0.72,
            "lexicon": {},
        },
        "export_profile": {"crf": 18, "preset": "medium", "profile": "high", "pix_fmt": "yuv420p",
                           "audio_bitrate_kbps": 160, "fade_out_seconds": 0.5},
        "quality_profile": {
            "required_scenes": ["solid_lattice", "gas_expansion"],
            "captions_min": 5,
            "av_tolerance_seconds": 0.15,
            "min_video_bitrate_bps": 500_000,
            "width": 1920,
            "height": 1080,
            "fps": 30,
            "codecs": {"video": "h264", "audio": "aac"},
            "loudness_target_lufs": -23.0,
            "loudness_tolerance_lufs": 3.0,
            "true_peak_max_dbtp": -1.0,
            "caption_language": "ar",
        },
    },
}

DEFAULT_PACK = "water_cycle"
GENERIC_SCENE = {"id": "main", "kind": "generic", "label": None, "cues": []}


def detect_language(prompt: str) -> str:
    lowered = prompt.lower()
    if ARABIC.search(prompt) or "arabic" in lowered or "عرب" in prompt:
        return "ar"
    return "auto"


def include_intro(prompt: str) -> bool:
    lowered = prompt.lower()
    if "without" in lowered and "intro" in lowered:
        return False
    return True


def resolve_scene_pack(prompt: str) -> str | None:
    """Return the registered pack id matching the prompt, or None (O1)."""
    lowered = prompt.lower()
    for pack_id, pack in SCENE_PACKS.items():
        if any(keyword in lowered for keyword in pack["keywords"]):
            return pack_id
    return None


def is_water_cycle(prompt: str) -> bool:
    return resolve_scene_pack(prompt) == DEFAULT_PACK


def _scenes_valid(scenes) -> bool:
    if not isinstance(scenes, list) or not scenes:
        return False
    ids = set()
    for scene in scenes:
        if not isinstance(scene, dict):
            return False
        if not ID_PATTERN.match(str(scene.get("id", ""))) or scene["id"] in ids:
            return False
        ids.add(scene["id"])
        if scene.get("kind") not in SCENE_KINDS:
            return False
        if not str(scene.get("label", "")).strip():
            return False
        cues = scene.get("cues", [])
        if cues and not all(isinstance(cue, str) and cue.strip() for cue in cues):
            return False
    return True


def _scenes_cover_required(scenes, required: list[str]) -> bool:
    return {s.get("kind") for s in scenes} >= set(required)


def build_plan(
    prompt: str,
    asset: Asset,
    language: str | None = None,
    intro: bool | None = None,
    title: str | None = None,
    summary: str | None = None,
    scenes: list[dict] | None = None,
    scene_source: str = "canonical",
    source: str = "planner",
    model: str | None = None,
    pack_id: str | None = None,
) -> dict:
    """Build the canonical, executable plan for the narrated-video template."""
    pack_id = pack_id if pack_id is not None else resolve_scene_pack(prompt)
    pack = SCENE_PACKS.get(pack_id) if pack_id else None
    water_cycle = pack_id == DEFAULT_PACK
    # The pack owns the language of its content; prompt detection is only the
    # fallback for unplanned/generic work (post-review: packs are the source of
    # truth, so an English pack cannot be planned as Arabic).
    language = language or (pack["captions_policy"].get("language") if pack else None) \
        or detect_language(prompt)
    intro = (bool(pack) and include_intro(prompt)) if intro is None else bool(intro)
    captions_policy = dict(pack["captions_policy"]) if pack else {
        "max_words_per_phrase": 6, "max_phrase_seconds": 3.4,
        "review_threshold": 0.72, "lexicon": {},
    }
    export_profile = dict(pack["export_profile"]) if pack else {
        "crf": 18, "preset": "medium", "profile": "high", "pix_fmt": "yuv420p",
        "audio_bitrate_kbps": 160, "fade_out_seconds": 0.5,
    }
    quality_profile = dict(pack["quality_profile"]) if pack else {
        "required_scenes": [], "captions_min": 1, "av_tolerance_seconds": 0.15,
        "min_video_bitrate_bps": 500_000, "width": 1920, "height": 1080, "fps": 30,
        "codecs": {"video": "h264", "audio": "aac"},
        "loudness_target_lufs": -23.0, "loudness_tolerance_lufs": 3.0,
        "true_peak_max_dbtp": -1.0,
    }
    if title is None:
        title = pack["title"] if pack else (prompt.strip().splitlines()[0][:120] or "Narrated video")
    if summary is None:
        summary = pack["summary"] if pack else (
            "Narration extracted, transcribed with word timing, captioned in a Remotion composition and validated before delivery.")
    if scenes is None:
        scenes = [dict(s) for s in pack["scenes"]] if pack else [
            {**GENERIC_SCENE, "label": title}
        ]
        scene_source = "canonical"

    nodes: list[dict] = [
        {"id": "probe", "engine": "ffmpeg", "op": "probe", "params": {},
         "depends_on": [], "inputs": {"asset": "source"}, "estimated_seconds": 5},
        {"id": "extract_audio", "engine": "ffmpeg", "op": "extract_audio",
         "params": {"codec": "aac", "bitrate_kbps": 128},
         "depends_on": ["probe"], "inputs": {"asset": "source"}, "estimated_seconds": 10},
        {"id": "transcribe", "engine": "whisperx", "op": "transcribe",
         "params": {"language": language, "model": "small", "word_timestamps": True},
         "depends_on": ["extract_audio"], "inputs": {"asset": "@extract_audio.0"},
         "estimated_seconds": 25},
    ]
    if intro:
        nodes.append({"id": "render_intro", "engine": "remotion", "op": "render_intro",
                      "params": {"composition": "WaterCycleIntro" if water_cycle else "ParticlesScene"},
                      "depends_on": [], "inputs": {}, "estimated_seconds": 20})
    nodes += [
        {"id": "render_narrated", "engine": "remotion", "op": "render_narrated",
         "params": {"title": title, "language": language, "scenes": scenes,
                    "captions_policy": captions_policy},
         "depends_on": ["extract_audio", "transcribe"],
         "inputs": {"asset": "@extract_audio.0", "srt": "@transcribe.0", "transcript": "@transcribe.1"},
         "estimated_seconds": 60},
        {"id": "concat", "engine": "ffmpeg", "op": "concat",
         "params": {"export": export_profile, "fade_out_seconds": export_profile["fade_out_seconds"],
                    "align_audio": True,
                    "loudnorm": {"target_lufs": quality_profile.get("loudness_target_lufs", -23.0),
                                 "true_peak_dbtp": -1.5, "lra": 11}},
         "depends_on": ["render_narrated"] + (["render_intro"] if intro else []),
         "inputs": {"main": "@render_narrated.0", **({"intro": "@render_intro.0"} if intro else {})},
         "estimated_seconds": 15},
        {"id": "validate", "engine": "ffmpeg", "op": "validate",
         "params": {"quality": quality_profile, "scenes": scenes},
         "depends_on": ["concat"],
         "inputs": {"asset": "@concat.0", "captions": "@render_narrated.1",
                    "captions_scenes": "@render_narrated.2"},
         "estimated_seconds": 10},
    ]
    return {
        "version": 2,
        "template": "narrated_video",
        "title": title,
        "summary": summary,
        "language": language,
        "include_intro": intro,
        "scenes": scenes,
        "scene_source": scene_source,
        "scene_pack": {"id": pack_id, "version": pack["version"]} if pack else None,
        "source_asset_id": asset.id,
        "captions": captions_policy,
        "export": export_profile,
        "quality": quality_profile,
        "nodes": nodes,
        "planner": {"source": source, "model": model},
    }


def _extract_json(content: str) -> dict | None:
    start = content.find("{")
    end = content.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        return json.loads(content[start:end + 1])
    except json.JSONDecodeError:
        return None


def _llm_plan(prompt: str, asset: Asset, settings: Settings) -> tuple[dict | None, str | None, str | None]:
    """Return (plan, model, error). The plan is canonical, built from allowed ops/scenes."""
    system = (
        "You are a media production planner for MEDIA FORGE. Respond with a single JSON object "
        "and no other text. Schema: {\"template\":\"narrated_video\",\"title\":string,"
        "\"summary\":string,\"language\":\"ar\"|\"en\"|\"auto\",\"include_intro\":boolean,"
        "\"scenes\":[{\"id\":string,\"kind\":\"evaporation\"|\"condensation\"|\"precipitation\"|"
        "\"collection\"|\"light_absorption\"|\"gas_exchange\"|\"orbit\"|\"rotation\"|"
        "\"magma_cooling\"|\"sediment_layering\"|\"solid_lattice\"|\"gas_expansion\"|\"generic\","
        "\"label\":string,\"cues\":string[]}],"
        "\"nodes\":[{\"id\":string,\"operation\":string,\"depends_on\":string[]}]}. "
        "Allowed operations only: probe, extract_audio, transcribe, render_intro, "
        "render_narrated, concat, validate. The system assigns input and output files; "
        "do not invent filenames or output parameters."
    )
    user = (
        f"User request: {prompt}\n"
        f"Available asset: id={asset.id}, name={asset.original_name}, kind={asset.kind}. "
        "Produce a plan for a narrated, captioned video using the uploaded asset as narration. "
        "Use the scenes of the matching registered pack; for the water cycle include four "
        "scenes: evaporation, condensation, precipitation and collection, with Arabic labels "
        "and narration cue words."
    )
    with tempfile.TemporaryDirectory() as tmp:
        out_path = Path(tmp) / "plan_response.json"
        args = ["z-ai", "chat", "--system", system, "-p", user, "-o", str(out_path)]
        try:
            proc = subprocess.run(args, capture_output=True, text=True, timeout=settings.llm_timeout_seconds)
        except subprocess.TimeoutExpired:
            return None, None, "llm timeout"
        if proc.returncode != 0 or not out_path.exists():
            return None, None, (proc.stderr or "llm call failed")[-300:]
        try:
            response = json.loads(out_path.read_text())
        except json.JSONDecodeError:
            return None, None, "llm response was not JSON"
        content = (response.get("choices") or [{}])[0].get("message", {}).get("content", "")
        model = response.get("model")
        payload = _extract_json(content)
        if not payload:
            return None, model, "llm did not return a plan object"
        ops = {
            str(node.get("operation") or node.get("op") or "").strip()
            for node in payload.get("nodes", []) if isinstance(node, dict)
        }
        missing = REQUIRED_OPS - ops
        if missing:
            return None, model, f"llm plan missing required operations: {sorted(missing)}"
        if not set(ops) <= ALLOWED_OPS:
            return None, model, "llm plan contains unsupported operations"
        language = payload.get("language")
        if language not in ("ar", "en", "auto"):
            language = detect_language(prompt)
        ai_scenes = payload.get("scenes")
        pack_id = resolve_scene_pack(prompt)
        if pack_id is not None:
            # Canonical scenes guarantee correct Arabic labels, narration cues and
            # stage timing; the AI still produces the plan and operation graph.
            scenes = [dict(s) for s in SCENE_PACKS[pack_id]["scenes"]]
            scene_source = "canonical"
        elif _scenes_valid(ai_scenes):
            scenes = ai_scenes
            scene_source = "ai"
        else:
            scenes = None
            scene_source = "canonical"
        plan = build_plan(
            prompt, asset, language=language,
            intro=payload.get("include_intro", True) if isinstance(payload.get("include_intro"), bool) else None,
            title=payload.get("title") or None,
            summary=payload.get("summary") or None,
            scenes=scenes, scene_source=scene_source,
            source="ai", model=model or "glm-4-plus",
            pack_id=pack_id,
        )
        return plan, model, None


def create_plan(
    prompt: str,
    asset: Asset,
    settings: Settings | None = None,
    use_ai: bool = True,
    scene_pack_policy: str | None = None,
) -> dict:
    """Build a plan.

    scene_pack_policy: "generic" (library default, silent template for unknown
    domains) or "refuse" (product default via Settings: fail loudly, O1).
    """
    policy = scene_pack_policy
    if policy is None and settings is not None:
        policy = getattr(settings, "scene_pack_policy", "generic")
    if policy is None:
        policy = "generic"

    pack_id = resolve_scene_pack(prompt)
    if pack_id is None and policy == "refuse":
        raise DomainNotPlannedError(prompt)

    if use_ai and settings is not None and settings.ai_planner_enabled:
        plan, model, error = _llm_plan(prompt, asset, settings)
        if plan is not None:
            return plan
        log.warning("AI planner unavailable, using template planner", extra={"job_id": f"error={error}"})
    plan = build_plan(prompt, asset, source="planner", pack_id=pack_id)
    if use_ai and settings is not None and settings.ai_planner_enabled:
        plan["planner"]["fallback_reason"] = "llm_unavailable_or_invalid"
    return plan


def validate_plan(plan: dict) -> list[str]:
    """Structural validation used before a plan is ever executed."""
    errors: list[str] = []
    if plan.get("template") != "narrated_video":
        errors.append("unsupported template")
    nodes = plan.get("nodes") or []
    ids = [n.get("id") for n in nodes]
    if len(ids) != len(set(ids)):
        errors.append("duplicate node ids")
    known = set(ids)
    for node in nodes:
        if not ID_PATTERN.match(str(node.get("id", ""))):
            errors.append(f"invalid node id: {node.get('id')}")
        if node.get("op") not in ALLOWED_OPS:
            errors.append(f"unsupported operation: {node.get('op')}")
        for dep in node.get("depends_on", []):
            if dep not in known:
                errors.append(f"unknown dependency: {dep}")
    if not set(ids) >= REQUIRED_OPS:
        errors.append("missing required nodes")
    scenes = plan.get("scenes") or []
    if not _scenes_valid(scenes):
        errors.append("plan must contain at least one valid scene")
    return errors


__all__ = [
    "ALLOWED_OPS", "REQUIRED_OPS", "SCENE_PACKS", "WATER_CYCLE_SCENES",
    "WATER_CYCLE_LEXICON", "DomainNotPlannedError", "build_plan", "create_plan",
    "detect_language", "include_intro", "is_water_cycle", "resolve_scene_pack",
    "validate_plan",
]
