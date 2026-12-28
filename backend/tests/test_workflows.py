from __future__ import annotations

from conftest import ARABIC_AUDIO, upload_asset, run_workflow_until_terminal


def _plan(client, project_id, asset_id, prompt=None, use_ai=False):
    return client.post(
        f"/api/v1/projects/{project_id}/workflows/plan",
        json={"prompt": prompt or "Create an Arabic educational video about the water cycle with captions and a 3D intro.",
              "asset_id": asset_id, "use_ai": use_ai},
    )


def test_template_plan_approval_and_execution(client):
    project = client.post("/api/v1/projects", json={"name": "Arabic Water Cycle"}).json()
    asset = upload_asset(client, project["id"], path=ARABIC_AUDIO, filename="narration.wav").json()

    planned = _plan(client, project["id"], asset["id"])
    assert planned.status_code == 201, planned.text
    workflow = planned.json()
    assert workflow["state"] == "proposed"
    assert workflow["source"] == "planner"
    ops = {node["op"] for node in workflow["plan"]["nodes"]}
    assert {"probe", "extract_audio", "transcribe", "render_narrated", "render_intro",
            "concat", "validate"} <= ops

    # Execution before approval is rejected.
    early = client.post(f"/api/v1/workflows/{workflow['id']}/execute")
    assert early.status_code == 409

    approved = client.post(f"/api/v1/workflows/{workflow['id']}/approve")
    assert approved.status_code == 200
    assert approved.json()["state"] == "approved"

    executed = client.post(f"/api/v1/workflows/{workflow['id']}/execute")
    assert executed.status_code == 200
    assert executed.json()["state"] == "executing"

    finished = run_workflow_until_terminal(client, workflow["id"])
    assert finished["state"] == "completed", finished
    result = finished["result"]
    assert result["video_asset_id"]
    assert result["srt_asset_id"]
    assert result["captions_scenes_asset_id"]
    assert result["validation"]["valid"] is True

    scene_kinds = {s["kind"] for s in finished["plan"]["scenes"]}
    assert {"evaporation", "condensation", "precipitation", "collection"} <= scene_kinds

    captions_scenes = client.get(f"/api/v1/assets/{result['captions_scenes_asset_id']}/download").json()
    assert captions_scenes["captions"] and len(captions_scenes["captions"]) >= 6
    assert len(captions_scenes["scenes"]) == 4
    assert captions_scenes["timing_method"] == "whisperx-attention-words"

    video = client.get(f"/api/v1/assets/{result['video_asset_id']}").json()
    assert video["kind"] == "video"
    assert video["status"] == "validated"
    download = client.get(video["download_url"])
    assert download.status_code == 200
    assert len(download.content) > 10_000

    srt = client.get(f"/api/v1/assets/{result['srt_asset_id']}").json()
    assert srt["kind"] == "subtitle"
    srt_text = client.get(srt["download_url"]).text
    assert srt_text.count("-->") >= 6
    assert any("\u0600" <= ch <= "\u06FF" for ch in srt_text)

    report = client.get(f"/api/v1/assets/{result['validation_asset_id']}/download").json()
    assert report["valid"] is True
    assert all(check["ok"] for check in report["checks"])
    assert report["video_bitrate"] >= 500_000

    # Every node reached a terminal state and the final validation job is recorded.
    assert all(node["state"] == "completed" for node in finished["nodes"].values())
    validate_node = finished["nodes"]["validate"]
    assert validate_node["job_state"] == "completed"


def test_ai_planner_or_fallback_is_recorded(client):
    project = client.post("/api/v1/projects", json={"name": "AI Plan"}).json()
    asset = upload_asset(client, project["id"], path=ARABIC_AUDIO, filename="narration.wav").json()
    planned = _plan(client, project["id"], asset["id"], use_ai=True)
    assert planned.status_code == 201, planned.text
    workflow = planned.json()
    assert workflow["source"] in ("ai", "planner")
    assert workflow["plan"]["planner"]["source"] == workflow["source"]


def test_workflow_nodes_use_validated_assets(client):
    project = client.post("/api/v1/projects", json={"name": "Node Outputs"}).json()
    asset = upload_asset(client, project["id"], path=ARABIC_AUDIO, filename="narration.wav").json()
    workflow = _plan(client, project["id"], asset["id"]).json()
    client.post(f"/api/v1/workflows/{workflow['id']}/approve")
    client.post(f"/api/v1/workflows/{workflow['id']}/execute")
    finished = run_workflow_until_terminal(client, workflow["id"])
    assert finished["state"] == "completed"
    for node_id, node in finished["nodes"].items():
        if node["state"] == "completed" and node_id != "probe":
            assert node.get("outputs"), node_id
