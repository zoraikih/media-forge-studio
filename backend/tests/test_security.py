from __future__ import annotations

import os

from app.core.config import get_settings


def test_requests_require_token_when_configured(client):
    get_settings.cache_clear()
    os.environ["MEDIAFORGE_AUTH_MODE"] = "token"
    os.environ["MEDIAFORGE_AUTH_TOKEN"] = "phase1-test-token-123"
    get_settings.cache_clear()
    try:
        anonymous = client.get("/api/v1/projects")
        assert anonymous.status_code == 401
        assert anonymous.json()["error"]["code"] == "unauthorized"

        wrong = client.get("/api/v1/projects", headers={"X-API-Key": "wrong"})
        assert wrong.status_code == 401

        header_ok = client.get("/api/v1/projects", headers={"X-API-Key": "phase1-test-token-123"})
        assert header_ok.status_code == 200

        bearer_ok = client.get(
            "/api/v1/projects", headers={"Authorization": "Bearer phase1-test-token-123"}
        )
        assert bearer_ok.status_code == 200

        # Health checks stay public for orchestration probes.
        assert client.get("/api/v1/health").status_code == 200
    finally:
        os.environ["MEDIAFORGE_AUTH_MODE"] = "none"
        os.environ.pop("MEDIAFORGE_AUTH_TOKEN", None)
        get_settings.cache_clear()


def test_auth_mode_none_is_rejected_in_prod(client, monkeypatch):
    import pytest

    from app.core.config import Settings

    with pytest.raises(RuntimeError):
        Settings(env="prod", auth_mode="none").ensure_auth_ready()
