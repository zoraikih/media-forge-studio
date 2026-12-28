"""Pydantic schemas (API contracts)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ErrorResponse(BaseModel):
    error: dict[str, Any] = Field(..., description="code, message, details")


class HealthResponse(BaseModel):
    status: str
    version: str
    database: str
    timestamp: datetime


class MetaResponse(BaseModel):
    api_version: str
    app_version: str
    auth_mode: str
    upload_max_bytes: int
    project_quota_bytes: int
    job_runner_enabled: bool
    engines: int
    skills: int
    # O5: security posture is observable, not assumed.
    rate_limit_enabled: bool = False
    rate_limit_requests: int = 0
    rate_limit_window_seconds: int = 0
    malware_scan_mode: str = "if_available"
    oidc_enabled: bool = False
    signed_url_backend: str = "local"


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=500)


class UserRead(ORMModel):
    id: str
    username: str
    role: str
    is_active: bool
    created_at: datetime


class LoginResponse(BaseModel):
    token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserRead


class MeResponse(BaseModel):
    mode: str
    subject: str
    role: str
    user: UserRead | None = None


class LogoutResponse(BaseModel):
    ok: bool
    revoked: bool


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("name must not be blank")
        return value


class ProjectRead(ORMModel):
    id: str
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime
    asset_count: int = 0
    job_count: int = 0
    workflow_count: int = 0


class AssetRead(ORMModel):
    id: str
    project_id: str
    original_name: str
    content_type: str
    size_bytes: int
    checksum_sha256: str
    kind: str
    role: str
    status: str
    metadata: dict = Field(default_factory=dict)
    created_at: datetime
    download_url: str | None = None


JobKind = Literal[
    "probe", "extract_audio", "concat", "validate",
    "transcribe", "render_narrated", "render_intro",
    "manim_render", "auto_silence_cut",
]


class JobCreate(BaseModel):
    kind: JobKind
    asset_id: str
    params: dict[str, Any] = Field(default_factory=dict)


class JobRead(ORMModel):
    id: str
    project_id: str
    asset_id: str | None
    workflow_id: str | None = None
    node_id: str | None = None
    kind: str
    state: str
    params: dict
    result: dict
    error_code: str | None
    error_message: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    updated_at: datetime
    outputs: list["JobOutputRead"] = Field(default_factory=list)


class JobEventRead(ORMModel):
    id: int
    job_id: str
    state: str
    message: str | None
    created_at: datetime


class JobOutputRead(ORMModel):
    id: int
    job_id: str
    asset_id: str
    label: str
    created_at: datetime


class JobCancelResponse(BaseModel):
    id: str
    state: str
    message: str


class EngineHealth(BaseModel):
    status: Literal["ok", "degraded", "error", "unknown"]
    detail: str


class EngineRead(ORMModel):
    id: str
    name: str
    adapter: str
    version: str
    capabilities: dict
    enabled: bool
    description: str | None
    health: EngineHealth | None = None
    checked_at: datetime | None = None


SkillGroup = Literal[
    "video", "audio", "image", "subtitle", "editing", "3d", "scientific", "qa", "processing"
]


class SkillCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120, pattern=r"^[a-z0-9][a-z0-9\-_]*$")
    group: SkillGroup
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    description: str | None = Field(default=None, max_length=2000)
    engine: str | None = None
    source: str = Field(default="user", max_length=60)
    metadata: dict = Field(default_factory=dict)


class SkillUpdate(BaseModel):
    enabled: bool | None = None
    description: str | None = Field(default=None, max_length=2000)
    metadata: dict | None = None


class SkillRead(ORMModel):
    id: str
    name: str
    group: str
    version: str
    description: str | None
    engine: str | None = None
    source: str
    metadata: dict
    enabled: bool
    created_at: datetime
    updated_at: datetime


class PlanNode(BaseModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9\-_]*$")
    engine: str
    op: str
    params: dict = Field(default_factory=dict)
    depends_on: list[str] = Field(default_factory=list)
    inputs: dict = Field(default_factory=dict)
    estimated_seconds: int | None = None


class Plan(BaseModel):
    version: int = 1
    template: str
    title: str
    summary: str | None = None
    language: str | None = None
    nodes: list[PlanNode]


class WorkflowPlanRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=2000)
    asset_id: str
    use_ai: bool = True


class WorkflowRead(ORMModel):
    id: str
    project_id: str
    title: str
    prompt: str
    template: str
    source: str
    model: str | None
    plan: dict
    nodes: dict
    state: str
    error_code: str | None
    error_message: str | None
    created_at: datetime
    approved_at: datetime | None
    executed_at: datetime | None
    finished_at: datetime | None
    result: dict


class RetentionReport(BaseModel):
    dry_run: bool
    retention_days: int
    matched_assets: int
    matched_bytes: int
    deleted_assets: int = 0
    deleted_bytes: int = 0


JobRead.model_rebuild()
