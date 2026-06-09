from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


TaskStatus = Literal["created", "running", "waiting_user", "completed", "failed", "cancelled"]
TaskStepStatus = Literal["pending", "running", "done", "failed", "skipped"]


class ToolResultRef(BaseModel):
    tool_name: str
    result_ref: str | None = None
    summary: str | None = None
    metadata: dict = Field(default_factory=dict)
    created_at: datetime | None = None


class TaskStep(BaseModel):
    name: str
    status: TaskStepStatus = "pending"
    input: dict = Field(default_factory=dict)
    output_ref: str | None = None
    error: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class TaskState(BaseModel):
    task_id: str
    user_id: str
    session_id: str
    task_type: str
    status: TaskStatus = "created"
    slots: dict = Field(default_factory=dict)
    steps: list[TaskStep] = Field(default_factory=list)
    tool_results: list[ToolResultRef] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class TaskStateCreateRequest(BaseModel):
    session_id: str
    task_type: str = Field(min_length=1, max_length=64)
    slots: dict = Field(default_factory=dict)


class TaskStateUpdateRequest(BaseModel):
    status: TaskStatus | None = None
    slots: dict | None = None
    steps: list[TaskStep] | None = None
    tool_results: list[ToolResultRef] | None = None
