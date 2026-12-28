from __future__ import annotations

import json

from conftest import SAMPLE_VIDEO, upload_asset, wait_for_state


def _project_with_video(client):
    project = client.post("/api/v1/projects", json={"name": "Jobs Project"}).json()
    asset = upload_asset(client, project["id"]).json()
    return project["id"], asset["id"]


def test_probe_job_completes_with_metadata(client):
    project_id, asset_id = _project_with_video(client)
    created = client.post(
        f"/api/v1/projects/{project_id}/jobs",
        json={"kind": "probe", "asset_id": asset_id},
    )
    assert created.status_code == 202, created.text
    job = created.json()
    assert job["state"] == "queued"

    job = wait_for_state(client, job["id"])
    assert job["state"] == "completed"
    assert any(s["type"] == "video" for s in job["result"]["streams"])
    assert job["error_code"] is None


def test_extract_audio_job_registers_validated_output(client):
    project_id, asset_id = _project_with_video(client)
    created = client.post(
        f"/api/v1/projects/{project_id}/jobs",
        json={"kind": "extract_audio", "asset_id": asset_id, "params": {"codec": "mp3", "bitrate_kbps": 128}},
    )
    assert created.status_code == 202, created.text
    job = wait_for_state(client, created.json()["id"])
    assert job["state"] == "completed"
    assert len(job["outputs"]) == 1

    output = job["outputs"][0]
    assert output["label"] == "extracted_audio"
    asset = client.get(f"/api/v1/assets/{output['asset_id']}").json()
    assert asset["kind"] == "audio"
    assert asset["role"] == "output"
    assert asset["status"] == "validated"
    assert any(s["type"] == "audio" for s in asset["metadata"]["streams"])

    download = client.get(asset["download_url"])
    assert download.status_code == 200
    assert len(download.content) > 1000


def test_job_events_stream_contains_transitions(client):
    project_id, asset_id = _project_with_video(client)
    job = client.post(
        f"/api/v1/projects/{project_id}/jobs", json={"kind": "probe", "asset_id": asset_id}
    ).json()
    job = wait_for_state(client, job["id"])

    with client.stream("GET", f"/api/v1/jobs/{job['id']}/events") as response:
        assert response.status_code == 200
        body = "".join(response.iter_text())
    assert "event: state" in body
    states = [json.loads(line[len("data: "):])["state"] for line in body.splitlines() if line.startswith("data: ")]
    assert "completed" in states
    assert states[0] == "queued"


def test_queued_job_can_be_cancelled(client, monkeypatch):
    import os

    from app.core.config import get_settings

    project_id, asset_id = _project_with_video(client)
    os.environ["MEDIAFORGE_JOB_RUNNER_ENABLED"] = "false"
    get_settings.cache_clear()
    try:
        created = client.post(
            f"/api/v1/projects/{project_id}/jobs", json={"kind": "probe", "asset_id": asset_id}
        )
        assert created.status_code == 202
        assert created.json()["state"] == "queued"

        cancelled = client.post(f"/api/v1/jobs/{created.json()['id']}/cancel")
        assert cancelled.status_code == 200
        assert cancelled.json()["state"] == "cancelled"
    finally:
        os.environ["MEDIAFORGE_JOB_RUNNER_ENABLED"] = "true"
        get_settings.cache_clear()


def test_cancel_finished_job_is_rejected(client):
    project_id, asset_id = _project_with_video(client)
    job = client.post(
        f"/api/v1/projects/{project_id}/jobs", json={"kind": "probe", "asset_id": asset_id}
    ).json()
    wait_for_state(client, job["id"])
    response = client.post(f"/api/v1/jobs/{job['id']}/cancel")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


def test_invalid_job_params_are_rejected(client, project_id):
    asset = upload_asset(client, project_id).json()
    response = client.post(
        f"/api/v1/projects/{project_id}/jobs",
        json={"kind": "extract_audio", "asset_id": asset["id"], "params": {"codec": "ogg"}},
    )
    assert response.status_code == 422
    assert "codec" in " ".join(str(e) for e in response.json()["error"]["details"])


def test_job_requires_asset_in_same_project(client):
    first = client.post("/api/v1/projects", json={"name": "One"}).json()
    second = client.post("/api/v1/projects", json={"name": "Two"}).json()
    asset = upload_asset(client, first["id"]).json()
    response = client.post(
        f"/api/v1/projects/{second['id']}/jobs", json={"kind": "probe", "asset_id": asset["id"]}
    )
    assert response.status_code == 404


def test_unknown_job_kind_is_rejected(client, project_id):
    asset = upload_asset(client, project_id).json()
    response = client.post(
        f"/api/v1/projects/{project_id}/jobs", json={"kind": "render_video", "asset_id": asset["id"]}
    )
    assert response.status_code in (400, 422)
