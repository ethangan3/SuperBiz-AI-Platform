from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class AIOpsDiagnosisCreateRequest(BaseModel):
    cluster: str | None = Field(default=None, max_length=128)
    namespace: str | None = Field(default=None, max_length=128)
    service_name: str = Field(min_length=1, max_length=128)
    alert_name: str = Field(min_length=1, max_length=255)
    time_range: dict[str, Any] = Field(default_factory=dict)
    problem_description: str | None = None


class AIOpsDiagnosisItem(BaseModel):
    id: str
    incident_id: str | None = None
    cluster: str | None
    namespace: str | None
    service_name: str
    alert_name: str
    time_range: dict[str, Any]
    problem_description: str | None
    status: str
    progress: int = 0
    report: str | None
    evidence: list[dict[str, Any]]
    error_message: str | None = None
    worker_job_id: str | None = None
    created_by: str
    created_at: datetime
    queued_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None
    cancel_requested_at: datetime | None = None
    timeout_seconds: int | None = None


class AIOpsDiagnosisEventItem(BaseModel):
    id: str
    task_id: str
    sequence: int
    event_type: str
    title: str
    detail: dict[str, Any]
    created_at: datetime


class AIOpsDiagnosisDetail(AIOpsDiagnosisItem):
    events: list[AIOpsDiagnosisEventItem] = Field(default_factory=list)


class AIOpsRunRequest(BaseModel):
    mode: Literal["full"] = "full"
