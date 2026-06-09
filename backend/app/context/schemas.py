from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from backend.app.context.policy import ContextPolicyDecision
from backend.app.memory.schemas import MemorySearchResult
from backend.app.task.task_state import TaskState


class Message(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    metadata: dict = Field(default_factory=dict)
    created_at: datetime | None = None


class ContextBudget(BaseModel):
    system_prompt: int = 4000
    current_query: int = 2000
    task_state: int = 3000
    recent_messages: int = 6000
    memories: int = 4000
    retrieved_docs: int = 8000
    tool_results: int = 6000
    output_reserved: int = 4000
    max_total: int = 32000


class RequestContext(BaseModel):
    user_id: str
    session_id: str
    query: str
    system_prompt: str
    recent_messages: list[Message] = Field(default_factory=list)
    session_summary: str | None = None
    task_state: TaskState | None = None
    retrieved_memories: list[MemorySearchResult] = Field(default_factory=list)
    retrieved_docs: list[dict] = Field(default_factory=list)
    available_tools: list[dict] = Field(default_factory=list)
    tool_results: list[dict] = Field(default_factory=list)
    context_policy: ContextPolicyDecision | None = None
    budget: ContextBudget = Field(default_factory=ContextBudget)


class ContextAssemblyResult(BaseModel):
    messages: list[dict[str, str]]
    budget_report: dict
    included: dict = Field(default_factory=dict)
    selected_memories: list[dict] = Field(default_factory=list)
    selected_docs: list[dict] = Field(default_factory=list)
    trimmed_sections: dict = Field(default_factory=dict)
