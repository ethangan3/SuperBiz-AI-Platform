from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class HealthComponent(BaseModel):
    name: str
    status: str
    message: str
    latency_ms: int | None = None
    detail: dict[str, Any] = Field(default_factory=dict)


class SystemHealthDetail(BaseModel):
    status: str
    service: str
    environment: str
    app_name: str
    checked_at: str
    components: list[HealthComponent] = Field(default_factory=list)


class DashboardMetric(BaseModel):
    label: str
    value: int | float | str
    trend: str
    tone: str


class DashboardTaskItem(BaseModel):
    id: str
    title: str
    task_type: str
    status: str
    progress: int
    created_at: datetime


class DashboardToolCallItem(BaseModel):
    tool_name: str
    server_name: str | None
    status: str
    duration_ms: int | None
    created_at: datetime


class DashboardSummary(BaseModel):
    metrics: list[DashboardMetric]
    health: SystemHealthDetail
    recent_tasks: list[DashboardTaskItem]
    recent_tool_calls: list[DashboardToolCallItem]
    knowledge_distribution: list[dict[str, Any]]
    agent_runs: list[dict[str, Any]]
    aiops: dict[str, Any]


class AuditLogItem(BaseModel):
    id: str
    user_id: str | None
    username: str | None = None
    action: str
    risk_level: str = "low"
    resource_type: str
    resource_id: str | None
    detail: dict[str, Any]
    ip_address: str | None
    created_at: datetime


class SystemConfigItem(BaseModel):
    key: str
    value: str | int | float | bool | list[str] | None
    description: str
    secret: bool = False


class DeploymentCheckItem(BaseModel):
    name: str
    status: str
    message: str
    remediation: str | None = None
    detail: dict[str, Any] = Field(default_factory=dict)


class DeploymentCheckReport(BaseModel):
    status: str
    checked_at: datetime
    items: list[DeploymentCheckItem] = Field(default_factory=list)


class BackupArtifact(BaseModel):
    name: str
    path: str
    size_bytes: int
    modified_at: datetime


class BackupStatusReport(BaseModel):
    status: str
    backup_dir: str
    checked_at: datetime
    postgres_latest: BackupArtifact | None = None
    storage_latest: BackupArtifact | None = None
    warnings: list[str] = Field(default_factory=list)
    commands: dict[str, str] = Field(default_factory=dict)
