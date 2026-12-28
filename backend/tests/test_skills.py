from __future__ import annotations


def test_seeded_skills_exist(client):
    response = client.get("/api/v1/skills")
    assert response.status_code == 200
    skills = response.json()
    assert len(skills) >= 6
    names = {s["name"] for s in skills}
    assert {"ffmpeg-probe", "whisperx-transcribe", "remotion-compose"} <= names
    assert all(s["engine"] is not None for s in skills)


def test_create_and_filter_skills(client):
    created = client.post(
        "/api/v1/skills",
        json={
            "name": "audio-loudness-normalize",
            "group": "audio",
            "version": "1.0.0",
            "description": "Normalize loudness before delivery",
            "engine": "ffmpeg",
            "metadata": {"stage": "audio"},
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["engine"] == "ffmpeg"

    filtered = client.get("/api/v1/skills?group=audio")
    assert filtered.status_code == 200
    assert any(s["name"] == "audio-loudness-normalize" for s in filtered.json())


def test_duplicate_skill_name_conflicts(client):
    payload = {"name": "ffmpeg-probe", "group": "processing", "version": "1.0.0"}
    response = client.post("/api/v1/skills", json=payload)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


def test_invalid_version_and_engine_are_rejected(client):
    bad_version = client.post(
        "/api/v1/skills", json={"name": "x-skill", "group": "video", "version": "not-semver"}
    )
    assert bad_version.status_code == 422

    bad_engine = client.post(
        "/api/v1/skills",
        json={"name": "y-skill", "group": "video", "version": "1.0.0", "engine": "unreal-engine"},
    )
    assert bad_engine.status_code == 422
    details = " ".join(str(d) for d in bad_engine.json()["error"]["details"])
    assert "not registered" in details


def test_disable_and_enable_skill(client):
    skills = client.get("/api/v1/skills").json()
    skill = next(s for s in skills if s["name"] == "ffmpeg-probe")

    disabled = client.patch(f"/api/v1/skills/{skill['id']}", json={"enabled": False})
    assert disabled.status_code == 200
    assert disabled.json()["enabled"] is False

    enabled = client.patch(f"/api/v1/skills/{skill['id']}", json={"enabled": True})
    assert enabled.status_code == 200
    assert enabled.json()["enabled"] is True


def test_skill_cannot_attach_to_disabled_engine(client, project_id):
    from app.db.models import Engine
    from app.db.session import get_session_factory

    db = get_session_factory()()
    try:
        engine = db.query(Engine).filter(Engine.name == "manim").one()
        engine.enabled = False
        db.commit()
    finally:
        db.close()

    response = client.post(
        "/api/v1/skills",
        json={"name": "manim-scene", "group": "scientific", "version": "1.0.0", "engine": "manim"},
    )
    assert response.status_code == 409

    db = get_session_factory()()
    try:
        engine = db.query(Engine).filter(Engine.name == "manim").one()
        engine.enabled = True
        db.commit()
    finally:
        db.close()
