"""Application configuration. All secrets and deployment-specific values come
from the environment; no credentials are hardcoded."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MEDIAFORGE_", env_file=".env", extra="ignore"
    )

    app_name: str = "MEDIA FORGE API"
    env: Literal["dev", "test", "prod"] = "dev"
    api_v1_prefix: str = "/api/v1"

    database_url: str = "sqlite:///./media-forge.db"

    auth_mode: Literal["token", "none", "oidc"] = "token"
    auth_token: str | None = None
    admin_username: str | None = None
    admin_password: str | None = None
    session_ttl_hours: int = 12

    # --- O5: rate limiting -------------------------------------------------
    # Identity is the client IP (or a trusted proxy header). The default is
    # off so local development and the test suite are not throttled; a prod
    # process refuses to boot unless it is enabled (ensure_deployment_safety).
    rate_limit_enabled: bool = False
    rate_limit_requests: int = 120
    rate_limit_window_seconds: int = 60
    rate_limit_burst: int = 20
    rate_limit_exempt_paths: str = (
        "/api/v1/health,/api/v1/meta,/docs,/redoc,/openapi.json,/"
    )
    rate_limit_trust_proxy: bool = False
    # In-memory bucket store. Correct for one process; multiple API workers
    # need a shared store (Redis) - documented limitation, not a claim.
    rate_limit_store: Literal["memory"] = "memory"

    # --- O5: OIDC / JWT bearer federation ----------------------------------
    oidc_enabled: bool = False
    oidc_issuer: str | None = None
    oidc_audience: str | None = None
    # JWKS URL. If unset, discovered from <issuer>/.well-known/openid-configuration.
    oidc_jwks_url: str | None = None
    oidc_username_claim: str = "preferred_username"
    oidc_roles_claim: str = "roles"
    oidc_admin_roles: str = "admin,mediaforge-admin"
    oidc_cache_seconds: int = 600
    oidc_algorithms: str = "RS256"
    # Migration aid: also accept the static admin token in oidc mode. Default
    # off so the federation cannot be bypassed by a leaked static token.
    oidc_allow_static_token: bool = False

    # --- O5: malware scanning ---------------------------------------------
    # off            : never scan, outcome recorded as "off"
    # if_available   : scan when an engine answers; otherwise record "unavailable"
    # required        : fail closed when no engine answers (503)
    malware_scan_mode: Literal["off", "if_available", "required"] = "if_available"
    malware_heuristic: bool = True
    clamav_host: str = "127.0.0.1"
    clamav_port: int = 3310
    clamav_timeout_seconds: int = 30

    # --- O5: signed / expiring download URLs -------------------------------
    signed_url_expiry_seconds: int = 900
    signed_url_max_expiry_seconds: int = 86400
    signed_url_secret: str | None = None
    s3_signed_url_expiry_seconds: int = 900

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    storage_backend: Literal["local", "s3"] = "local"
    storage_root: str = "./data"
    s3_endpoint_url: str | None = None
    s3_bucket: str | None = None
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    s3_region: str | None = None

    models_dir: str = "../models"
    remotion_project_dir: str = "../validation/remotion"
    manim_bin: str = "../venvs/manim/bin/manim"
    manim_scene_file: str = "../validation/manim/scene.py"

    ai_planner_enabled: bool = True
    llm_timeout_seconds: int = 90
    # O1: unknown scene domains are refused loudly by default (no silent templates).
    scene_pack_policy: Literal["refuse", "generic"] = "refuse"
    # O3: measured compute cost of the reference host (2 vCPU / 4.1 GiB, no GPU),
    # used only to annotate ledgers with an estimated cost in USD.
    cpu_cost_usd_per_hour: float = 0.122

    upload_max_bytes: int = 500 * 1024 * 1024
    project_quota_bytes: int = 5 * 1024 * 1024 * 1024
    job_timeout_seconds: int = 300
    stale_job_seconds: int = 600
    job_runner_enabled: bool = False

    retention_days: int = 0
    log_format: Literal["json", "text"] = "json"
    log_level: str = "INFO"

    @field_validator("auth_token")
    @classmethod
    def _strip_token(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def ensure_auth_ready(self) -> None:
        if self.auth_mode == "token" and not self.auth_token:
            if not self.admin_username and not self.admin_password:
                raise RuntimeError(
                    "MEDIAFORGE_AUTH_TOKEN or MEDIAFORGE_ADMIN_USERNAME/PASSWORD "
                    "must be set when MEDIAFORGE_AUTH_MODE=token"
                )
        if self.auth_mode == "none" and self.env not in ("dev", "test"):
            raise RuntimeError(
                "MEDIAFORGE_AUTH_MODE=none is only allowed in dev/test environments"
            )
        if self.auth_mode == "oidc":
            if not self.oidc_issuer:
                raise RuntimeError("MEDIAFORGE_OIDC_ISSUER must be set for MEDIAFORGE_AUTH_MODE=oidc")
            if not self.oidc_jwks_url and not self.oidc_issuer.startswith("https://"):
                raise RuntimeError(
                    "MEDIAFORGE_OIDC_JWKS_URL must be set (or the issuer must be https) "
                    "for OIDC JWKS discovery"
                )

    def ensure_deployment_safety(self) -> None:
        """O5 minimum before any exposure.

        These are boot-time refusals, not warnings: a process that would serve
        traffic without the security minimum must not start. Dev and test are
        exempt so local work and the test suite stay usable.
        """
        if self.env in ("dev", "test"):
            return
        if not self.rate_limit_enabled:
            raise RuntimeError(
                "MEDIAFORGE_RATE_LIMIT_ENABLED must be true outside dev/test "
                "(rate limiting is the first line against credential stuffing)"
            )
        if self.storage_backend == "s3" and not self.s3_bucket:
            raise RuntimeError("MEDIAFORGE_S3_BUCKET must be set for the s3 storage backend")
        if self.storage_backend == "local" and not self.signed_url_secret:
            raise RuntimeError(
                "MEDIAFORGE_SIGNED_URL_SECRET must be set for local signed download URLs"
            )
        if self.malware_scan_mode == "off":
            raise RuntimeError(
                "MEDIAFORGE_MALWARE_SCAN_MODE=off is not allowed outside dev/test"
            )

    @property
    def rate_limit_exempt_path_list(self) -> set[str]:
        return {p.strip() for p in self.rate_limit_exempt_paths.split(",") if p.strip()}

    @property
    def oidc_algorithm_list(self) -> list[str]:
        return [a.strip() for a in self.oidc_algorithms.split(",") if a.strip()]

    @property
    def oidc_admin_role_list(self) -> set[str]:
        return {r.strip() for r in self.oidc_admin_roles.split(",") if r.strip()}


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_auth_ready()
    settings.ensure_deployment_safety()
    return settings
