from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


IncidentSeverity = Literal["critical", "warning", "info"]
IncidentStatus = Literal["open", "diagnosing", "mitigating", "resolved", "closed"]


class IncidentCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    severity: IncidentSeverity = "warning"
    cluster: str | None = Field(default=None, max_length=128)
    namespace: str | None = Field(default=None, max_length=128)
    service_name: str = Field(min_length=1, max_length=128)
    alert_name: str = Field(min_length=1, max_length=255)
    time_range: dict[str, Any] = Field(default_factory=dict)
    description: str | None = None
    labels: dict[str, Any] = Field(default_factory=dict)
    source: str = Field(default="manual", max_length=64)
    assignee_id: str | None = None


class IncidentUpdateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    severity: IncidentSeverity | None = None
    status: IncidentStatus | None = None
    cluster: str | None = Field(default=None, max_length=128)
    namespace: str | None = Field(default=None, max_length=128)
    service_name: str | None = Field(default=None, max_length=128)
    alert_name: str | None = Field(default=None, max_length=255)
    time_range: dict[str, Any] | None = None
    description: str | None = None
    labels: dict[str, Any] | None = None
    assignee_id: str | None = None
    root_cause: str | None = None
    impact_summary: str | None = None
    resolution_summary: str | None = None


class IncidentResolveRequest(BaseModel):
    resolution_summary: str | None = None
    root_cause: str | None = None


class IncidentCommentCreateRequest(BaseModel):
    body: str = Field(min_length=1)


class IncidentItem(BaseModel):
    id: str
    title: str
    severity: str
    status: str
    cluster: str | None
    namespace: str | None
    service_name: str
    alert_name: str
    time_range: dict[str, Any]
    description: str | None
    labels: dict[str, Any]
    source: str
    current_diagnosis_task_id: str | None
    root_cause: str | None
    impact_summary: str | None
    resolution_summary: str | None
    created_by: str | None
    assignee_id: str | None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    closed_at: datetime | None
    event_count: int = 0
    evidence_count: int = 0
    comment_count: int = 0


class IncidentEventItem(BaseModel):
    id: str
    incident_id: str
    event_type: str
    title: str
    detail: dict[str, Any]
    created_by: str | None
    created_at: datetime


class IncidentEvidenceItem(BaseModel):
    id: str
    incident_id: str
    diagnosis_task_id: str | None
    source: str
    title: str
    summary: str | None
    severity: str
    confidence: int
    payload: dict[str, Any]
    created_at: datetime


class IncidentCommentItem(BaseModel):
    id: str
    incident_id: str
    body: str
    created_by: str | None
    created_at: datetime


class IncidentDetail(IncidentItem):
    events: list[IncidentEventItem] = Field(default_factory=list)
    evidence: list[IncidentEvidenceItem] = Field(default_factory=list)
    comments: list[IncidentCommentItem] = Field(default_factory=list)


class IncidentDiagnoseResult(BaseModel):
    incident_id: str
    task_id: str
    status: str
    message: str
