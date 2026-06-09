from datetime import datetime

from pydantic import BaseModel, Field


class TaskListItem(BaseModel):
    id: str
    source: str = "task"
    task_type: str
    status: str
    progress: int
    title: str
    payload: dict
    result: dict | None = None
    error_message: str | None = None
    worker_job_id: str | None = None
    created_by: str | None = None
    created_at: datetime
    queued_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    cancel_requested_at: datetime | None = None
    timeout_seconds: int | None = None


class TaskEventItem(BaseModel):
    id: str
    source: str
    task_id: str
    sequence: int
    event_type: str
    level: str
    title: str
    message: str | None = None
    detail: dict
    created_at: datetime


class TaskLogItem(BaseModel):
    id: str
    source: str
    task_id: str
    level: str
    message: str
    detail: dict
    created_at: datetime


class TaskDetailItem(TaskListItem):
    events: list[TaskEventItem] = Field(default_factory=list)
    logs: list[TaskLogItem] = Field(default_factory=list)


class TaskRetryResult(BaseModel):
    id: str
    source: str
    status: str
    message: str
