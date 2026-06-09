from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


MemoryScope = Literal["user", "session", "project", "team", "global"]
MemoryType = Literal["preference", "profile", "task_state", "episodic", "knowledge", "constraint"]
MemorySource = Literal["user_explicit", "user_implicit", "system", "tool", "manual"]
MemoryStatus = Literal["active", "pending", "pending_conflict", "archived"]


class MemoryItem(BaseModel):
    memory_id: str
    user_id: str
    session_id: str | None = None
    scope: MemoryScope = "user"
    memory_type: MemoryType
    content: str
    summary: str | None = None
    metadata: dict = Field(default_factory=dict)
    source: MemorySource = "system"
    confidence: float = Field(default=0.7, ge=0, le=1)
    importance: float = Field(default=0.5, ge=0, le=1)
    access_count: int = Field(default=0, ge=0)
    status: MemoryStatus = "active"
    reason: str | None = None
    needs_confirmation: bool = False
    source_message_id: str | None = None
    last_accessed_at: datetime | None = None
    embedding_status: str | None = None
    embedding_model: str | None = None
    embedding_updated_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None = None


class MemoryCreateRequest(BaseModel):
    session_id: str | None = None
    scope: MemoryScope = "user"
    memory_type: MemoryType
    content: str = Field(min_length=1, max_length=4000)
    summary: str | None = Field(default=None, max_length=1000)
    metadata: dict = Field(default_factory=dict)
    source: MemorySource = "manual"
    confidence: float = Field(default=0.8, ge=0, le=1)
    importance: float = Field(default=0.5, ge=0, le=1)
    status: MemoryStatus = "active"
    reason: str | None = Field(default=None, max_length=1000)
    needs_confirmation: bool = False
    expires_at: datetime | None = None


class MemoryUpdateRequest(BaseModel):
    scope: MemoryScope | None = None
    memory_type: MemoryType | None = None
    content: str | None = Field(default=None, min_length=1, max_length=4000)
    summary: str | None = Field(default=None, max_length=1000)
    metadata: dict | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    importance: float | None = Field(default=None, ge=0, le=1)
    status: MemoryStatus | None = None
    reason: str | None = Field(default=None, max_length=1000)
    needs_confirmation: bool | None = None
    expires_at: datetime | None = None


class MemorySearchResult(MemoryItem):
    score: float = 0
    score_breakdown: dict = Field(default_factory=dict)
    match_reason: str | None = None


class MemoryCandidate(BaseModel):
    scope: MemoryScope = "user"
    memory_type: MemoryType
    content: str
    summary: str | None = None
    metadata: dict = Field(default_factory=dict)
    source: MemorySource
    confidence: float = Field(default=0.7, ge=0, le=1)
    importance: float = Field(default=0.5, ge=0, le=1)
    reason: str | None = None
    needs_confirmation: bool = False


class MemoryWriteReport(BaseModel):
    """Debug-friendly report for one memory write pass."""

    candidates: list[dict] = Field(default_factory=list)
    saved_memory_ids: list[str] = Field(default_factory=list)
    pending_memory_ids: list[str] = Field(default_factory=list)
    merged_memory_ids: list[str] = Field(default_factory=list)
    rejected: list[dict] = Field(default_factory=list)
