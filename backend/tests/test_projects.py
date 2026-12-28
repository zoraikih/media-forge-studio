from __future__ import annotations


def test_project_crud(client):
    created = client.post(
        "/api/v1/projects", json={"name": "  Water Cycle Explainer  ", "description": "60 s educational video"}
    )
    assert created.status_code == 201
    body = created.json()
    assert body["name"] == "Water Cycle Explainer"
    assert body["asset_count"] == 0
    assert body["job_count"] == 0

    fetched = client.get(f"/api/v1/projects/{body['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == body["id"]

    listed = client.get("/api/v1/projects")
    assert listed.status_code == 200
    assert any(p["id"] == body["id"] for p in listed.json())

    patched = client.patch(
        f"/api/v1/projects/{body['id']}",
        json={"description": "updated for the tablet layout"},
    )
    assert patched.status_code == 200
    assert patched.json()["description"] == "updated for the tablet layout"


def test_missing_project_returns_structured_error(client):
    response = client.get("/api/v1/projects/does-not-exist")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert "Project not found" in error["message"]


def test_empty_name_is_rejected(client):
    response = client.post("/api/v1/projects", json={"name": "   "})
    assert response.status_code in (400, 422)
    assert "error" in response.json()
