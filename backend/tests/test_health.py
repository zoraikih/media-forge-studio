from __future__ import annotations


def test_health_is_public_and_ok(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["version"]


def test_meta_reports_capabilities(client):
    response = client.get("/api/v1/meta")
    assert response.status_code == 200
    body = response.json()
    assert body["engines"] >= 5
    assert body["skills"] >= 6
    assert body["job_runner_enabled"] is True
    assert body["upload_max_bytes"] == 50 * 1024 * 1024


def test_root_info(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["docs"] == "/docs"
