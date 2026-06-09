from __future__ import annotations

import json
import logging
import os
import sys
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.exceptions import AppException
from backend.app.models import MCPServer, Tool, ToolCallLog, User


logger = logging.getLogger("backend.mcp_client")


def utc_now() -> datetime:
    return datetime.now(UTC)


class MCPClientService:
    @asynccontextmanager
    async def connect(self, server: MCPServer) -> AsyncGenerator[ClientSession, None]:
        transport = normalize_transport(server.transport)
        config = server.connection_config or {}

        if transport == "stdio":
            params = StdioServerParameters(
                command=resolve_stdio_command(server.address),
                args=[str(item) for item in config.get("args", [])],
                cwd=resolve_cwd(config.get("cwd")),
                env=merge_process_env(config.get("env")),
            )
            async with stdio_client(params) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    yield session
            return

        if transport == "streamable_http":
            headers = normalize_string_dict(config.get("headers")) or None
            timeout = float(config.get("timeout_seconds") or 30)
            async with httpx.AsyncClient(headers=headers, timeout=timeout) as http_client:
                async with streamable_http_client(server.address, http_client=http_client) as (
                    read_stream,
                    write_stream,
                    _get_session_id,
                ):
                    async with ClientSession(read_stream, write_stream) as session:
                        await session.initialize()
                        yield session
            return

        raise AppException(f"不支持的 MCP transport: {server.transport}", code=400601, status_code=400)

    async def list_remote_tools(self, server: MCPServer) -> list[dict[str, Any]]:
        async with self.connect(server) as session:
            result = await session.list_tools()
            return [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "schema": tool.inputSchema,
                    "output_schema": tool.outputSchema,
                }
                for tool in result.tools
            ]

    async def health_check(self, db: AsyncSession, server: MCPServer) -> dict[str, Any]:
        try:
            tools = await self.list_remote_tools(server)
        except Exception as exc:
            logger.exception("mcp health check failed server_id=%s name=%s", server.id, server.name)
            server.status = "offline"
            server.last_error = str(exc)[:2000]
            await db.commit()
            return {
                "status": "offline",
                "tool_count": 0,
                "tools": [],
                "error_message": str(exc),
            }

        server.status = "online"
        server.last_connected_at = utc_now()
        server.last_error = None
        await db.commit()
        return {
            "status": "online",
            "tool_count": len(tools),
            "tools": [item["name"] for item in tools],
            "error_message": None,
        }

    async def sync_server_tools(self, db: AsyncSession, server: MCPServer) -> dict[str, Any]:
        remote_tools = await self.list_remote_tools(server)
        remote_names = {item["name"] for item in remote_tools}

        result = await db.execute(select(Tool).where(Tool.server_id == server.id))
        existing_tools = {tool.name: tool for tool in result.scalars().all()}

        for item in remote_tools:
            tool = existing_tools.get(item["name"])
            if tool is None:
                db.add(
                    Tool(
                        server_id=server.id,
                        name=item["name"],
                        description=item["description"],
                        schema=item["schema"] or {},
                        status="enabled",
                    )
                )
            else:
                tool.description = item["description"]
                tool.schema = item["schema"] or {}
                if tool.status == "disabled":
                    tool.status = "enabled"

        disabled_count = 0
        for name, tool in existing_tools.items():
            if name not in remote_names and tool.status != "disabled":
                tool.status = "disabled"
                disabled_count += 1

        server.status = "online"
        server.last_connected_at = utc_now()
        server.last_error = None
        await db.commit()

        return {
            "server_id": server.id,
            "synced_count": len(remote_tools),
            "disabled_count": disabled_count,
            "tools": sorted(remote_names),
        }

    async def call_tool(
        self,
        db: AsyncSession,
        *,
        tool: Tool,
        current_user: User | None = None,
        agent_id: str | None = None,
        arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        server = await self.get_server_for_tool(db, tool)
        started_at = time.perf_counter()
        try:
            async with self.connect(server) as session:
                raw_result = await session.call_tool(tool.name, arguments or {})
            duration_ms = int((time.perf_counter() - started_at) * 1000)
            result = serialize_tool_result(raw_result)
            db.add(
                ToolCallLog(
                    user_id=current_user.id if current_user else None,
                    agent_id=agent_id,
                    tool_name=tool.name,
                    server_name=server.name,
                    args_summary=safe_args_summary(arguments or {}),
                    status="success",
                    duration_ms=duration_ms,
                )
            )
            await db.commit()
            return {
                "tool_id": tool.id,
                "tool_name": tool.name,
                "server_name": server.name,
                "status": "success",
                "duration_ms": duration_ms,
                "result": result,
            }
        except Exception as exc:
            duration_ms = int((time.perf_counter() - started_at) * 1000)
            db.add(
                ToolCallLog(
                    user_id=current_user.id if current_user else None,
                    agent_id=agent_id,
                    tool_name=tool.name,
                    server_name=server.name if server else None,
                    args_summary=safe_args_summary(arguments or {}),
                    status="failed",
                    duration_ms=duration_ms,
                    error_message=str(exc)[:2000],
                )
            )
            await db.commit()
            raise AppException(f"MCP 工具调用失败: {exc}", code=500601, status_code=500) from exc

    async def get_server_for_tool(self, db: AsyncSession, tool: Tool) -> MCPServer:
        if not tool.server_id:
            raise AppException("工具未绑定 MCP Server", code=400602, status_code=400)

        result = await db.execute(select(MCPServer).where(MCPServer.id == tool.server_id))
        server = result.scalar_one_or_none()
        if server is None:
            raise AppException("MCP Server 不存在", code=404601, status_code=404)
        if server.status == "disabled":
            raise AppException("MCP Server 已停用", code=400603, status_code=400)
        return server


def normalize_transport(value: str) -> str:
    if value in {"http", "streamable-http", "streamable_http"}:
        return "streamable_http"
    return value


def resolve_stdio_command(command: str) -> str:
    if command in {"python", "python.exe", "__python__"}:
        return sys.executable
    return command


def resolve_cwd(value: Any) -> str | None:
    if not value:
        return None
    path = Path(str(value))
    if not path.is_absolute():
        path = Path.cwd() / path
    return str(path)


def normalize_string_dict(value: Any) -> dict[str, str] | None:
    if not isinstance(value, dict):
        return None
    return {str(key): str(item) for key, item in value.items() if item is not None}


def merge_process_env(value: Any) -> dict[str, str] | None:
    custom_env = normalize_string_dict(value)
    if custom_env is None:
        return None
    return {**os.environ, **custom_env}


def serialize_tool_result(result: Any) -> dict[str, Any]:
    dumped = result.model_dump(mode="json", by_alias=True)
    text_parts = []
    for item in getattr(result, "content", []) or []:
        if getattr(item, "type", None) == "text":
            text_parts.append(getattr(item, "text", ""))

    return {
        "is_error": dumped.get("isError", False),
        "content": dumped.get("content", []),
        "structured_content": dumped.get("structuredContent"),
        "text": "\n".join(part for part in text_parts if part),
    }


def safe_args_summary(arguments: dict[str, Any]) -> dict[str, Any]:
    text = json.dumps(arguments, ensure_ascii=False, default=str)
    if len(text) <= 1200:
        return arguments
    return {"truncated": True, "preview": text[:1200]}


mcp_client_service = MCPClientService()
