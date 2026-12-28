"""Skills registry: built-in skill catalog, validation and enable/disable rules.

A skill is a named, versioned unit of work that one engine can perform. The
catalog is data; nothing here knows how to render or transcribe. Skills are
metadata only (the planner and the orchestrator read them), so a skill can be
created, disabled or re-pointed at runtime without touching engine code.
"""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import conflict, validation_error
from ..db.models import Engine, Skill
from ..engines.registry import engine_names

SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")

# Built-in skills. Each maps to exactly one registered engine; `op` is the
# job kind the engine executes for that skill.
DEFAULT_SKILLS: list[dict] = [
    {
        "name": "ffmpeg-probe", "group": "processing", "version": "1.0.0",
        "description": "Probe a media file for streams, duration and codecs",
        "engine": "ffmpeg", "metadata": {"op": "probe", "stage": "ingest"},
    },
    {
        "name": "ffmpeg-extract-audio", "group": "audio", "version": "1.0.0",
        "description": "Extract a normalized audio track from a media file",
        "engine": "ffmpeg", "metadata": {"op": "extract_audio", "stage": "audio"},
    },
    {
        "name": "ffmpeg-concat", "group": "video", "version": "1.0.0",
        "description": "Concatenate rendered segments with a measured A/V policy",
        "engine": "ffmpeg", "metadata": {"op": "concat", "stage": "assembly"},
    },
    {
        "name": "validate-media", "group": "qa", "version": "1.0.0",
        "description": "Run the quality-gate matrix against a rendered artifact",
        "engine": "ffmpeg", "metadata": {"op": "validate", "stage": "qa"},
    },
    {
        "name": "whisperx-transcribe", "group": "subtitle", "version": "1.0.0",
        "description": "Transcribe speech with word-level timestamps",
        "engine": "whisperx", "metadata": {"op": "transcribe", "stage": "speech"},
    },
    {
        "name": "remotion-compose", "group": "video", "version": "1.0.0",
        "description": "Render a captioned composition from a scene plan",
        "engine": "remotion", "metadata": {"op": "render_narrated", "stage": "render"},
    },
    {
        "name": "remotion-intro", "group": "3d", "version": "1.0.0",
        "description": "Render a Three.js title intro",
        "engine": "remotion", "metadata": {"op": "render_intro", "stage": "render"},
    },
    {
        "name": "manim-scene", "group": "scientific", "version": "1.0.0",
        "description": "Render a scientific animation with Manim",
        "engine": "manim", "metadata": {"op": "manim_render", "stage": "render"},
    },
    {
        "name": "auto-editor-cut", "group": "editing", "version": "1.0.0",
        "description": "Silence-aware rough cut with auto-editor",
        "engine": "auto-editor", "metadata": {"op": "auto_silence_cut", "stage": "editing"},
    },
]


def skill_to_dict(skill: Skill) -> dict:
    """Serialize a Skill ORM row for the API (engine resolved to its name)."""
    engine_name = skill.engine.name if skill.engine is not None else None
    return {
        "id": skill.id,
        "name": skill.name,
        "group": skill.group,
        "version": skill.version,
        "description": skill.description,
        "engine": engine_name,
        "source": skill.source,
        "metadata": skill.metadata_json or {},
        "enabled": bool(skill.enabled),
        "created_at": skill.created_at,
        "updated_at": skill.updated_at,
    }


def validate_skill_payload(data: dict, db: Session) -> None:
    """Reject invalid skill payloads before they reach the database.

    Rules enforced here (the Pydantic schema enforces the field shapes):
      * version must be semver (defence in depth if the payload is built
        in Python rather than parsed from JSON);
      * a skill's engine must be a registered engine;
      * a duplicate skill name is a 409 conflict, not a 500.
    """
    version = str(data.get("version", ""))
    if not SEMVER_RE.match(version):
        raise validation_error(
            "Skill version must be semver (MAJOR.MINOR.PATCH)",
            [f"field 'version': '{version}' is not semver (MAJOR.MINOR.PATCH)"],
        )

    engine_name = data.get("engine")
    if engine_name:
        registered = set(engine_names())
        if engine_name not in registered:
            raise validation_error(
                f"Engine '{engine_name}' is not registered",
                [
                    f"field 'engine': '{engine_name}' is not registered "
                    f"(registered engines: {', '.join(sorted(registered))})"
                ],
            )

    name = data.get("name")
    existing = db.scalar(select(Skill).where(Skill.name == name)) if name else None
    if existing is not None:
        raise conflict(
            f"Skill '{name}' already exists",
            {"field": "name", "value": name},
        )


def seed_default_skills(db: Session) -> int:
    """Insert the built-in catalog once. Safe to call on every boot."""
    created = 0
    for spec in DEFAULT_SKILLS:
        if db.scalar(select(Skill).where(Skill.name == spec["name"])) is not None:
            continue
        engine = db.scalar(select(Engine).where(Engine.name == spec["engine"]))
        db.add(Skill(
            name=spec["name"], group=spec["group"], version=spec["version"],
            description=spec.get("description"),
            engine_id=engine.id if engine is not None else None,
            source="builtin", metadata_json=spec.get("metadata") or {}, enabled=True,
        ))
        created += 1
    if created:
        db.commit()
    return created


def set_skill_enabled(db: Session, skill: Skill, enabled: bool) -> None:
    """Flip a skill's enabled flag; a skill cannot be enabled while its engine
    is disabled (that would advertise work no worker can execute)."""
    if enabled and skill.engine is not None and not skill.engine.enabled:
        raise conflict(
            f"Engine '{skill.engine.name}' is disabled; enable the engine first",
            {"engine": skill.engine.name},
        )
    skill.enabled = enabled


__all__ = [
    "DEFAULT_SKILLS", "seed_default_skills", "set_skill_enabled",
    "skill_to_dict", "validate_skill_payload",
]
