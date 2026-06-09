from typing import Annotated
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select

from backend.app.core.deps import DbSession, require_permission
from backend.app.core.exceptions import AppException
from backend.app.models import MCPServer, Task, Tool, ToolCallLog, User
from backend.app.schemas.mcp import (
    MCPHealthCheckResult,
    MCPServerCreateRequest,
    MCPServerItem,
    MCPServerUpdateRequest,
    SyncToolsResult,
    ToolCallLogItem,
    ToolCallResult,
    ToolItem,
    ToolTestCallRequest,
)
from backend.app.schemas.pagination import PageResponse, build_page_response, normalize_pagination, page_offset
from backend.app.schemas.response import ApiResponse, success_response
from backend.app.services.audit import write_audit_log
from backend.app.services.mcp_client import mcp_client_service, normalize_transport
from backend.app.services.task_events import write_task_event
from backend.app.services.task_queue import enqueue_mcp_tool_sync


router = APIRouter(prefix="/mcp", tags=["MCP"])
CanManageTools = Annotated[User, Depends(require_permission("tools:manage"))]


def utc_now() -> datetime:
    return datetime.now(UTC)


async def get_server_or_404(db: DbSession, server_id: str) -> MCPServer:
    result = await db.execute(select(MCPServer).where(MCPServer.id == server_id))
    server = result.scalar_one_or_none()
    if server is None:
        raise AppException("MCP Server 不存在", code=404601, status_code=404)
    return server


async def get_tool_or_404(db: DbSession, tool_id: str) -> Tool:
    result = await db.execute(select(Tool).where(Tool.id == tool_id))
    tool = result.scalar_one_or_none()
    if tool is None:
        raise AppException("工具不存在", code=404602, status_code=404)
    return tool


def server_to_item(server: MCPServer) -> MCPServerItem:
    return MCPServerItem(
        id=server.id,
        name=server.name,
        address=server.address,
        transport=server.transport,
        description=server.description,
        status=server.status,
        connection_config=server.connection_config,
        last_connected_at=server.last_connected_at,
        last_error=server.last_error,
        created_by=server.created_by,
        created_at=server.created_at,
        updated_at=server.updated_at,
    )


def tool_to_item(tool: Tool, server_name: str | None = None) -> ToolItem:
    return ToolItem(
        id=tool.id,
        server_id=tool.server_id,
        server_name=server_name,
        name=tool.name,
        description=tool.description,
        input_schema=tool.schema,
        status=tool.status,
        created_at=tool.created_at,
        updated_at=tool.updated_at,
    )


def log_to_item(log: ToolCallLog) -> ToolCallLogItem:
    return ToolCallLogItem(
        id=log.id,
        user_id=log.user_id,
        agent_id=log.agent_id,
        tool_name=log.tool_name,
        server_name=log.server_name,
        args_summary=log.args_summary,
        status=log.status,
        duration_ms=log.duration_ms,
        error_message=log.error_message,
        created_at=log.created_at,
    )


def dump_response(model) -> dict:
    return model.model_dump(by_alias=True)


@router.get("/servers", response_model=ApiResponse[list[MCPServerItem]])
async def list_servers(request: Request, db: DbSession, _: CanManageTools) -> dict:
    result = await db.execute(select(MCPServer).order_by(MCPServer.created_at.asc()))
    items = [dump_response(server_to_item(server)) for server in result.scalars().all()]
    return success_response(items, request_id=getattr(request.state, "request_id", None))


@router.post("/servers", response_model=ApiResponse[MCPServerItem])
async def create_server(
    payload: MCPServerCreateRequest,
    request: Request,
    db: DbSession,
    current_user: CanManageTools,
) -> dict:
    existing_result = await db.execute(select(MCPServer).where(MCPServer.name == payload.name))
    if existing_result.scalar_one_or_none() is not None:
        raise AppException("MCP Server 名称已存在", code=409601, status_code=409)

    server = MCPServer(
        name=payload.name,
        address=payload.address,
        transport=normalize_transport(payload.transport),
        description=payload.description,
        connection_config=payload.connection_config,
        created_by=current_user.id,
    )
    db.add(server)
    await write_audit_log(
        db,
        action="mcp.server.create",
        resource_type="mcp_server",
        resource_id=server.id,
        user_id=current_user.id,
        detail=payload.model_dump(),
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response(
        dump_response(server_to_item(server)),
        request_id=getattr(request.state, "request_id", None),
    )


@router.patch("/servers/{server_id}", response_model=ApiResponse[MCPServerItem])
async def update_server(
    server_id: str,
    payload: MCPServerUpdateRequest,
    request: Request,
    db: DbSession,
    current_user: CanManageTools,
) -> dict:
    server = await get_server_or_404(db, server_id)
    update_data = payload.model_dump(exclude_unset=True)
    if payload.name is not None:
        server.name = payload.name
    if payload.address is not None:
        server.address = payload.address
    if payload.transport is not None:
        server.transport = normalize_transport(payload.transport)
    if "description" in update_data:
        server.description = payload.description
    if payload.status is not None:
        server.status = payload.status
    if payload.connection_config is not None:
        server.connection_config = payload.connection_config

    await write_audit_log(
        db,
        action="mcp.server.update",
        resource_type="mcp_server",
        resource_id=server.id,
        user_id=current_user.id,
        detail=update_data,
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response(
        dump_response(server_to_item(server)),
        request_id=getattr(request.state, "request_id", None),
    )


@router.post("/servers/{server_id}/health-check", response_model=ApiResponse[MCPHealthCheckResult])
async def health_check_server(server_id: str, request: Request, db: DbSession, _: CanManageTools) -> dict:
    server = await get_server_or_404(db, server_id)
    result = await mcp_client_service.health_check(db, server)
    return success_response(result, request_id=getattr(request.state, "request_id", None))


@router.post("/servers/{server_id}/sync-tools", response_model=ApiResponse[SyncToolsResult])
async def sync_server_tools(server_id: str, request: Request, db: DbSession, _: CanManageTools) -> dict:
    server = await get_server_or_404(db, server_id)
    result = await mcp_client_service.sync_server_tools(db, server)
    return success_response(result, request_id=getattr(request.state, "request_id", None))


@router.post("/servers/{server_id}/sync-tools/async", response_model=ApiResponse[dict])
async def sync_server_tools_async(
    server_id: str,
    request: Request,
    db: DbSession,
    current_user: CanManageTools,
) -> dict:
    server = await get_server_or_404(db, server_id)
    task = Task(
        task_type="mcp_tool_sync",
        status="pending",
        progress=0,
        title=f"同步 MCP 工具: {server.name}",
        payload={"server_id": server.id, "server_name": server.name},
        created_by=current_user.id,
    )
    db.add(task)
    await db.flush()
    job_id = await enqueue_mcp_tool_sync(server.id, task.id, current_user.id)
    task.status = "queued"
    task.queued_at = utc_now()
    task.worker_job_id = job_id
    await write_task_event(
        db,
        source="mcp",
        task_id=task.id,
        event_type="queued",
        title="MCP 工具同步任务已入队",
        detail={"worker_job_id": job_id, "server_name": server.name},
    )
    await db.commit()
    return success_response(
        {
            "id": task.id,
            "source": "mcp",
            "status": task.status,
            "message": "MCP 工具同步任务已提交",
        },
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/tools", response_model=ApiResponse[list[ToolItem]])
async def list_tools(
    request: Request,
    db: DbSession,
    _: CanManageTools,
    server_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict:
    statement = select(Tool, MCPServer.name).outerjoin(MCPServer, Tool.server_id == MCPServer.id)
    if server_id:
        statement = statement.where(Tool.server_id == server_id)
    if status:
        statement = statement.where(Tool.status == status)
    statement = statement.order_by(Tool.updated_at.desc())
    result = await db.execute(statement)
    items = [dump_response(tool_to_item(tool, server_name)) for tool, server_name in result.all()]
    return success_response(items, request_id=getattr(request.state, "request_id", None))


@router.post("/tools/{tool_id}/test-call", response_model=ApiResponse[ToolCallResult])
async def test_call_tool(
    tool_id: str,
    payload: ToolTestCallRequest,
    request: Request,
    db: DbSession,
    current_user: CanManageTools,
) -> dict:
    tool = await get_tool_or_404(db, tool_id)
    result = await mcp_client_service.call_tool(
        db,
        tool=tool,
        current_user=current_user,
        arguments=payload.arguments,
    )
    return success_response(result, request_id=getattr(request.state, "request_id", None))


def apply_tool_call_log_filters(statement, *, status: str | None, tool_name: str | None, server_name: str | None):
    if status:
        statement = statement.where(ToolCallLog.status == status)
    if tool_name:
        statement = statement.where(ToolCallLog.tool_name.ilike(f"%{tool_name}%"))
    if server_name:
        statement = statement.where(ToolCallLog.server_name.ilike(f"%{server_name}%"))
    return statement


@router.get("/tool-call-logs", response_model=ApiResponse[list[ToolCallLogItem] | PageResponse[ToolCallLogItem]])
async def list_tool_call_logs(
    request: Request,
    db: DbSession,
    _: CanManageTools,
    limit: int = Query(default=100, ge=1, le=500),
    paged: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    tool_name: str | None = Query(default=None),
    server_name: str | None = Query(default=None),
) -> dict:
    if paged:
        normalized_page, normalized_size = normalize_pagination(page, page_size)
        count_statement = apply_tool_call_log_filters(
            select(func.count(ToolCallLog.id)),
            status=status,
            tool_name=tool_name,
            server_name=server_name,
        )
        total_result = await db.execute(count_statement)
        total = int(total_result.scalar_one())
        statement = apply_tool_call_log_filters(
            select(ToolCallLog).order_by(ToolCallLog.created_at.desc()),
            status=status,
            tool_name=tool_name,
            server_name=server_name,
        ).offset(page_offset(normalized_page, normalized_size)).limit(normalized_size)
        result = await db.execute(statement)
        items = [log_to_item(log).model_dump() for log in result.scalars().all()]
        data = build_page_response(items, total=total, page=normalized_page, page_size=normalized_size)
        return success_response(data.model_dump(), request_id=getattr(request.state, "request_id", None))

    statement = apply_tool_call_log_filters(
        select(ToolCallLog).order_by(ToolCallLog.created_at.desc()).limit(limit),
        status=status,
        tool_name=tool_name,
        server_name=server_name,
    )
    result = await db.execute(statement)
    items = [log_to_item(log).model_dump() for log in result.scalars().all()]
    return success_response(items, request_id=getattr(request.state, "request_id", None))
