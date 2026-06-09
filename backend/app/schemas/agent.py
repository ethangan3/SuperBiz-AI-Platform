from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AgentUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = None
    system_prompt: str | None = Field(default=None, min_length=1)
    model_settings: dict[str, Any] | None = Field(default=None, alias="model_config")
    change_note: str | None = Field(default=None, max_length=1000)

    model_config = ConfigDict(populate_by_name=True)


class AgentStatusUpdateRequest(BaseModel):
    status: str = Field(pattern="^(enabled|disabled)$")


class AgentLifecycleUpdateRequest(BaseModel):
    lifecycle_status: str = Field(pattern="^(draft|testing|published|disabled)$")


class AgentKnowledgeBaseBindRequest(BaseModel):
    knowledge_base_ids: list[str] = Field(default_factory=list)


class AgentToolBindRequest(BaseModel):
    tool_ids: list[str] = Field(default_factory=list)


class AgentKnowledgeBaseBindingItem(BaseModel):
    id: str
    name: str
    description: str | None = None
    visibility: str


class AgentToolBindingItem(BaseModel):
    id: str
    name: str
    description: str | None = None
    status: str


class AgentRunItem(BaseModel):
    id: str
    agent_id: str
    user_id: str | None
    session_id: str | None
    status: str
    input_summary: str
    output_summary: str | None
    model: str | None
    prompt_version_id: str | None = None
    source_count: int
    duration_ms: int | None
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    estimated_cost: float = 0
    tool_call_count: int = 0
    error_message: str | None
    run_metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    completed_at: datetime | None


class AgentListItem(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    code: str
    name: str
    description: str | None
    status: str
    lifecycle_status: str = "published"
    model_settings: dict[str, Any] = Field(default_factory=dict, alias="model_config")
    knowledge_base_count: int = 0
    tool_count: int = 0
    run_count: int = 0
    last_run_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class AgentDetail(AgentListItem):
    system_prompt: str
    knowledge_bases: list[AgentKnowledgeBaseBindingItem] = Field(default_factory=list)
    tools: list[AgentToolBindingItem] = Field(default_factory=list)
    recent_runs: list[AgentRunItem] = Field(default_factory=list)


class AgentPromptVersionItem(BaseModel):
    id: str
    agent_id: str
    version: int
    system_prompt: str
    model_settings: dict[str, Any] = Field(default_factory=dict, alias="model_config")
    change_note: str | None = None
    created_by: str | None = None
    created_at: datetime

    model_config = ConfigDict(populate_by_name=True)


class AgentEvalSetCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = None


class AgentEvalSetItem(BaseModel):
    id: str
    agent_id: str
    name: str
    description: str | None = None
    case_count: int = 0
    created_by: str | None = None
    created_at: datetime
    updated_at: datetime


class AgentEvalCaseCreateRequest(BaseModel):
    input: str = Field(min_length=1, max_length=4000)
    expected_output: str | None = Field(default=None, max_length=4000)
    expected_sources: list[str] = Field(default_factory=list)
    should_call_tools: bool = False
    tags: list[str] = Field(default_factory=list)


class AgentEvalCaseItem(BaseModel):
    id: str
    eval_set_id: str
    input: str
    expected_output: str | None = None
    expected_sources: list[str] = Field(default_factory=list)
    should_call_tools: bool = False
    tags: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class AgentEvalRunCreateRequest(BaseModel):
    top_k: int = Field(default=5, ge=1, le=20)


class AgentEvalResultItem(BaseModel):
    id: str
    run_id: str
    case_id: str
    actual_output: str | None = None
    sources: list[dict[str, Any]] = Field(default_factory=list)
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    passed: bool
    score: float
    reason: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class AgentEvalRunItem(BaseModel):
    id: str
    eval_set_id: str
    agent_id: str
    status: str
    summary: dict[str, Any] = Field(default_factory=dict)
    score: float = 0
    task_id: str | None = None
    created_by: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    results: list[AgentEvalResultItem] = Field(default_factory=list)


class AgentAnalyticsItem(BaseModel):
    total_runs: int = 0
    success_runs: int = 0
    failed_runs: int = 0
    success_rate: float = 0
    failure_rate: float = 0
    avg_duration_ms: float | None = None
    p95_duration_ms: int | None = None
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_tokens: int = 0
    estimated_cost: float = 0
    tool_call_count: int = 0
    model_distribution: dict[str, int] = Field(default_factory=dict)
