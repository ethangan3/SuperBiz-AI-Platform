from datetime import datetime

from pydantic import BaseModel, Field


class AgentItem(BaseModel):
    id: str
    code: str
    name: str
    description: str | None
    status: str


class ChatSessionCreateRequest(BaseModel):
    agent_id: str | None = None
    title: str | None = Field(default=None, max_length=255)


class ChatSessionItem(BaseModel):
    id: str
    agent_id: str | None
    title: str
    summary: str | None = None
    created_at: datetime
    updated_at: datetime


class ChatMessageItem(BaseModel):
    id: str
    session_id: str
    role: str
    content: str
    message_metadata: dict = Field(default_factory=dict)
    created_at: datetime


class ChatSessionDetail(ChatSessionItem):
    messages: list[ChatMessageItem] = Field(default_factory=list)


class ChatStreamRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    knowledge_base_ids: list[str] = Field(default_factory=list)
    top_k: int = Field(default=5, ge=1, le=10)
