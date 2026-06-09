from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


MCPTransport = Literal["stdio", "streamable_http", "streamable-http", "http"]


class MCPServerCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    address: str = Field(min_length=1, max_length=512)
    transport: MCPTransport = "stdio"
    description: str | None = None
    connection_config: dict[str, Any] = Field(default_factory=dict)


class MCPServerUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    address: str | None = Field(default=None, min_length=1, max_length=512)
    transport: MCPTransport | None = None
    description: str | None = None
    status: Literal["unknown", "online", "offline", "disabled"] | None = None
    connection_config: dict[str, Any] | None = None


class MCPServerItem(BaseModel):
    id: str
    name: str
    address: str
    transport: str
    description: str | None
    status: str
    connection_config: dict[str, Any] = Field(default_factory=dict)
    last_connected_at: datetime | None
    last_error: str | None
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class MCPHealthCheckResult(BaseModel):
    status: str
    tool_count: int = 0
    tools: list[str] = Field(default_factory=list)
    error_message: str | None = None


class SyncToolsResult(BaseModel):
    server_id: str
    synced_count: int
    disabled_count: int
    tools: list[str] = Field(default_factory=list)


class ToolItem(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    server_id: str | None
    server_name: str | None = None
    name: str
    description: str | None
    input_schema: dict[str, Any] = Field(default_factory=dict, alias="schema")
    status: str
    created_at: datetime
    updated_at: datetime


class ToolTestCallRequest(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolCallResult(BaseModel):
    tool_id: str
    tool_name: str
    server_name: str | None
    status: str
    duration_ms: int
    result: dict[str, Any]


class ToolCallLogItem(BaseModel):
    id: str
    user_id: str | None
    agent_id: str | None
    tool_name: str
    server_name: str | None
    args_summary: dict[str, Any]
    status: str
    duration_ms: int | None
    error_message: str | None
    created_at: datetime
