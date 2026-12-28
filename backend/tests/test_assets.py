from __future__ import annotations

import hashlib

from conftest import SAMPLE_AUDIO, SAMPLE_VIDEO, upload_asset


def test_upload_real_video_probes_metadata(client, project_id):
    response = upload_asset(client, project_id)
    assert response.status_code == 201, response.text
    asset = response.json()
    assert asset["kind"] == "video"
    assert asset["status"] == "ready"
    assert asset["size_bytes"] == SAMPLE_VIDEO.stat().st_size
    assert len(asset["checksum_sha256"]) == 64
    assert asset["download_url"].endswith(f"/assets/{asset['id']}/download")

    streams = asset["metadata"]["streams"]
    assert any(s["type"] == "video" and s["codec"] == "h264" for s in streams)
    assert any(s["type"] == "audio" for s in streams)
    assert asset["metadata"]["duration_s"] == 5.0


def test_checksum_matches_file_content(client, project_id):
    response = upload_asset(client, project_id)
    asset = response.json()
    digest = hashlib.sha256(SAMPLE_VIDEO.read_bytes()).hexdigest()
    assert asset["checksum_sha256"] == digest


def test_download_returns_original_bytes(client, project_id):
    asset = upload_asset(client, project_id).json()
    response = client.get(asset["download_url"])
    assert response.status_code == 200
    assert len(response.content) == SAMPLE_VIDEO.stat().st_size
    assert "attachment" in response.headers["content-disposition"]


def test_upload_rejects_disallowed_extension(client, project_id):
    response = client.post(
        f"/api/v1/projects/{project_id}/assets",
        files={"file": ("payload.exe", b"MZ" + b"\x00" * 64, "application/octet-stream")},
    )
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_media"


def test_upload_rejects_mismatched_content(client, project_id):
    response = client.post(
        f"/api/v1/projects/{project_id}/assets",
        files={"file": ("fake.mp4", b"this is plain text, not an mp4", "video/mp4")},
    )
    assert response.status_code == 415
    assert "does not match" in response.json()["error"]["message"]


def test_upload_accepts_text_documents(client, project_id):
    response = client.post(
        f"/api/v1/projects/{project_id}/assets",
        files={"file": ("notes.txt", b"subtitle timing notes", "text/plain")},
    )
    assert response.status_code == 201
    assert response.json()["kind"] == "document"


def test_project_quota_is_enforced(client, project_id):
    first = upload_asset(client, project_id)
    assert first.status_code == 201
    second = upload_asset(client, project_id)
    assert second.status_code == 413
    assert second.json()["error"]["code"] == "payload_too_large"


def test_list_assets(client, project_id):
    upload_asset(client, project_id)
    response = client.get(f"/api/v1/projects/{project_id}/assets")
    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["original_name"] == "sample.mp4"


def test_upload_audio_asset(client, project_id):
    response = upload_asset(client, project_id, path=SAMPLE_AUDIO, filename="voice.wav")
    assert response.status_code == 201
    asset = response.json()
    assert asset["kind"] == "audio"
    assert any(s["type"] == "audio" for s in asset["metadata"]["streams"])
