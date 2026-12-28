"""Workflow planner: natural-language prompt -> validated structured plan.

Two providers behind one function:
- ZaiPlanner: calls the platform LLM (z-ai CLI) with a constrained JSON prompt.
  Model output is never trusted: only the template, title, summary, language and
  the set of allowed operations are read; the dataflow graph is then rebuilt
  canonically from the allowlist. This keeps AI planning real while preventing
  invented files or arbitrary operations.
- TemplatePlanner: deterministic fallback used when the LLM is unavailable or
  returns an unusable plan. The workflow source records which planner produced it.

No planner output is ever executed directly; engine adapters receive only
validated parameters.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import tempfile
from pathlib import Path

from ..core.config import Settings
from ..db.models import Asset

log = logging.getLogger("mediaforge.planner")

ALLOWED_OPS = {"probe", "extract_audio", "concat", "validate", "transcribe",
               "render_narrated", "render_intro"}
REQUIRED_OPS = {"probe", "extract_audio", "transcribe", "render_narrated", "concat", "validate"}
OP_ENGINE = {
    "probe": "ffmpeg", "extract_audio": "ffmpeg", "concat": "ffmpeg", "validate": "ffmpeg",
    "transcribe": "whisperx", "render_narrated": "remotion", "render_intro": "remotion",
}
ARABIC = re.compile(r"[\u0600-\u06FF]")
ID_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9\-_]*$")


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


def build_plan(
    prompt: str,
    asset: Asset,
    language: str | None = None,
    intro: bool | None = None,
    title: str | None = None,
    summary: str | None = None,
    source: str = "planner",
    model: str | None = None,
) -> dict:
    """Build the canonical, executable plan for the narrated-video template."""
    language = language or detect_language(prompt)
    intro = include_intro(prompt) if intro is None else bool(intro)
    title = (title or prompt.strip().splitlines()[0][:120] or "Narrated video").strip()
    nodes: list[dict] = [
        {"id": "probe", "engine": "ffmpeg", "op": "probe", "params": {},
         "depends_on": [], "inputs": {"asset": "source"}, "estimated_seconds": 5},
        {"id": "extract_audio", "engine": "ffmpeg", "op": "extract_audio",
         "params": {"codec": "aac", "bitrate_kbps": 128},
         "depends_on": ["probe"], "inputs": {"asset": "source"}, "estimated_seconds": 10},
        {"id": "transcribe", "engine": "whisperx", "op": "transcribe",
         "params": {"language": language, "model": "base", "word_timestamps": True},
         "depends_on": ["extract_audio"], "inputs": {"asset": "@extract_audio.0"},
         "estimated_seconds": 25},
    ]
    if intro:
        nodes.append({"id": "render_intro", "engine": "remotion", "op": "render_intro",
                      "params": {"composition": "SolarSystemScene"}, "depends_on": [],
                      "inputs": {}, "estimated_seconds": 20})
    nodes += [
        {"id": "render_narrated", "engine": "remotion", "op": "render_narrated",
         "params": {"title": title, "language": language},
         "depends_on": ["extract_audio", "transcribe"],
         "inputs": {"asset": "@extract_audio.0", "srt": "@transcribe.0"},
         "estimated_seconds": 60},
        {"id": "concat", "engine": "ffmpeg", "op": "concat", "params": {},
         "depends_on": ["render_narrated"] + (["render_intro"] if intro else []),
         "inputs": {"main": "@render_narrated.0", **({"intro": "@render_intro.0"} if intro else {})},
         "estimated_seconds": 15},
        {"id": "validate", "engine": "ffmpeg", "op": "validate", "params": {},
         "depends_on": ["concat"], "inputs": {"asset": "@concat.0"}, "estimated_seconds": 10},
    ]
    return {
        "version": 1,
        "template": "narrated_video",
        "title": title,
        "summary": summary or "Narration extracted, transcribed with word timing, captioned in a Remotion composition and validated before delivery.",
        "language": language,
        "include_intro": intro,
        "source_asset_id": asset.id,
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
    """Return (plan, model, error). The plan is canonical, built from allowed ops."""
    system = (
        "You are a media production planner for MEDIA FORGE. Respond with a single JSON object "
        "and no other text. Schema: {\"template\":\"narrated_video\",\"title\":string,"
        "\"summary\":string,\"language\":\"ar\"|\"en\"|\"auto\",\"include_intro\":boolean,"
        "\"nodes\":[{\"id\":string,\"operation\":string,\"depends_on\":string[]}]}. "
        "Allowed operations only: probe, extract_audio, transcribe, render_intro, "
        "render_narrated, concat, validate. The system assigns input and output files; "
        "do not invent filenames or output parameters."
    )
    user = (
        f"User request: {prompt}\n"
        f"Available asset: id={asset.id}, name={asset.original_name}, kind={asset.kind}. "
        "Produce a plan for a narrated, captioned video using the uploaded asset as narration."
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
        plan = build_plan(
            prompt, asset, language=language,
            intro=payload.get("include_intro", True) if isinstance(payload.get("include_intro"), bool) else None,
            title=payload.get("title") or None,
            summary=payload.get("summary") or None,
            source="ai", model=model or "glm-4-plus",
        )
        # Remove optional intro if the LLM explicitly excluded it.
        if plan["include_intro"] is False:
            plan["nodes"] = [n for n in plan["nodes"] if n["id"] != "render_intro"]
            concat = next(n for n in plan["nodes"] if n["id"] == "concat")
            concat["depends_on"] = [d for d in concat["depends_on"] if d != "render_intro"]
            concat["inputs"].pop("intro", None)
        return plan, model, None


def create_plan(prompt: str, asset: Asset, settings: Settings, use_ai: bool = True) -> dict:
    if use_ai and settings.ai_planner_enabled:
        plan, model, error = _llm_plan(prompt, asset, settings)
        if plan is not None:
            return plan
        log.warning("AI planner unavailable, using template planner", extra={"job_id": f"error={error}"})
    plan = build_plan(prompt, asset, source="planner")
    if use_ai and settings.ai_planner_enabled:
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
    return errors


__all__ = ["ALLOWED_OPS", "REQUIRED_OPS", "build_plan", "create_plan", "detect_language",
           "include_intro", "validate_plan"]
