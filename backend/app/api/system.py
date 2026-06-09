from __future__ import annotations

import csv
import io
import json
import time
from datetime import UTC, datetime
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pymilvus import connections, utility
from redis.asyncio import Redis
from sqlalchemy import func, select, text

from backend.app.core.config import get_settings
from backend.app.core.deps import DbSession, require_permission
from backend.app.core.metrics import CONTENT_TYPE_LATEST, render_prometheus_metrics
from backend.app.core.redaction import audit_risk_level, redact_sensitive_data
from backend.app.models import (
    Agent,
    AgentRun,
    AIOpsDiagnosisTask,
    AuditLog,
    Document,
    DocumentChunk,
    KnowledgeBase,
    MCPServer,
    Task,
    ToolCallLog,
    User,
)
from backend.app.schemas.response import ApiResponse, success_response
from backend.app.schemas.pagination import PageResponse, build_page_response, normalize_pagination, page_offset
from backend.app.schemas.system import (
    AuditLogItem,
    BackupStatusReport,
    DashboardMetric,
    DashboardSummary,
    DashboardTaskItem,
    DashboardToolCallItem,
    DeploymentCheckReport,
    HealthComponent,
    SystemConfigItem,
    SystemHealthDetail,
)
from backend.app.services.backup_status import build_backup_status
from backend.app.services.deployment_check import build_deployment_check


router = APIRouter(prefix="/system", tags=["System"])
CanViewDashboard = Annotated[User, Depends(require_permission("dashboard:view"))]
CanViewSystem = Annotated[User, Depends(require_permission("system:view"))]
CanViewAudit = Annotated[User, Depends(require_permission("audit:view"))]


@router.get("/health", response_model=ApiResponse[SystemHealthDetail])
async def system_health(request: Request, db: DbSession) -> dict:
    health = await build_system_health(db)
    return success_response(health.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.get("/dashboard", response_model=ApiResponse[DashboardSummary])
async def dashboard_summary(request: Request, db: DbSession, _: CanViewDashboard) -> dict:
    health = await build_system_health(db, deep=False)
    summary = DashboardSummary(
        metrics=await build_dashboard_metrics(db),
        health=health,
        recent_tasks=await build_recent_tasks(db),
        recent_tool_calls=await build_recent_tool_calls(db),
        knowledge_distribution=await build_knowledge_distribution(db),
        agent_runs=await build_agent_run_stats(db),
        aiops=await build_aiops_summary(db),
    )
    return success_response(summary.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.get("/audit-logs", response_model=ApiResponse[list[AuditLogItem] | PageResponse[AuditLogItem]])
async def list_audit_logs(
    request: Request,
    db: DbSession,
    _: CanViewAudit,
    action: str | None = Query(default=None),
    resource_type: str | None = Query(default=None),
    user_id: str | None = Query(default=None),
    risk_level: str | None = Query(default=None, pattern="^(low|medium|high)$"),
    created_from: datetime | None = Query(default=None),
    created_to: datetime | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    paged: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict:
    if paged:
        page_data = await query_audit_log_page(
            db,
            action=action,
            resource_type=resource_type,
            user_id=user_id,
            risk_level=risk_level,
            created_from=created_from,
            created_to=created_to,
            page=page,
            page_size=page_size,
        )
        return success_response(page_data.model_dump(), request_id=getattr(request.state, "request_id", None))

    items = await query_audit_log_items(
        db,
        action=action,
        resource_type=resource_type,
        user_id=user_id,
        risk_level=risk_level,
        created_from=created_from,
        created_to=created_to,
        limit=limit,
        offset=offset,
    )
    return success_response([item.model_dump() for item in items], request_id=getattr(request.state, "request_id", None))


@router.get("/audit-logs/export")
async def export_audit_logs(
    db: DbSession,
    _: CanViewAudit,
    action: str | None = Query(default=None),
    resource_type: str | None = Query(default=None),
    user_id: str | None = Query(default=None),
    risk_level: str | None = Query(default=None, pattern="^(low|medium|high)$"),
    created_from: datetime | None = Query(default=None),
    created_to: datetime | None = Query(default=None),
    format: str = Query(default="csv", pattern="^(csv|json)$"),
    limit: int = Query(default=5000, ge=1, le=10000),
) -> Response:
    items = await query_audit_log_items(
        db,
        action=action,
        resource_type=resource_type,
        user_id=user_id,
        risk_level=risk_level,
        created_from=created_from,
        created_to=created_to,
        limit=limit,
        offset=0,
    )
    if format == "json":
        content = json.dumps([item.model_dump(mode="json") for item in items], ensure_ascii=False, indent=2)
        return Response(
            content=content,
            media_type="application/json",
            headers={"Content-Disposition": "attachment; filename=audit_logs.json"},
        )

    output = io.StringIO()
    writer = csv.DictWriter(
        output,
        fieldnames=[
            "id",
            "created_at",
            "risk_level",
            "action",
            "resource_type",
            "resource_id",
            "user_id",
            "username",
            "ip_address",
            "detail",
        ],
    )
    writer.writeheader()
    for item in items:
        row = item.model_dump(mode="json")
        row["detail"] = json.dumps(row["detail"], ensure_ascii=False)
        writer.writerow(row)
    return Response(
        content=output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=audit_logs.csv"},
    )


@router.get("/metrics")
async def system_metrics(db: DbSession) -> Response:
    return Response(content=await render_prometheus_metrics(db), media_type=CONTENT_TYPE_LATEST)


@router.get("/deployment-check", response_model=ApiResponse[DeploymentCheckReport])
async def deployment_check(request: Request, db: DbSession, _: CanViewSystem) -> dict:
    report = await build_deployment_check(db)
    return success_response(report.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.get("/backup/status", response_model=ApiResponse[BackupStatusReport])
async def backup_status(request: Request, _: CanViewSystem) -> dict:
    report = build_backup_status()
    return success_response(report.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.get("/config", response_model=ApiResponse[list[SystemConfigItem]])
async def system_config(request: Request, _: CanViewSystem) -> dict:
    settings = get_settings()
    items = [
        SystemConfigItem(key="APP_ENV", value=settings.app_env, description="运行环境"),
        SystemConfigItem(key="API_PREFIX", value=settings.api_prefix, description="API 前缀"),
        SystemConfigItem(key="DATABASE_URL", value=mask_secret(settings.database_url), description="数据库连接", secret=True),
        SystemConfigItem(key="REDIS_URL", value=mask_secret(settings.redis_url), description="Redis 连接", secret=True),
        SystemConfigItem(key="VECTOR_STORE_PROVIDER", value=settings.vector_store_provider, description="向量库类型"),
        SystemConfigItem(key="MILVUS_HOST", value=settings.milvus_host, description="Milvus Host"),
        SystemConfigItem(key="MILVUS_PORT", value=settings.milvus_port, description="Milvus Port"),
        SystemConfigItem(key="EMBEDDING_PROVIDER", value=settings.embedding_provider, description="Embedding Provider"),
        SystemConfigItem(key="EMBEDDING_DIMENSION", value=settings.embedding_dimension, description="Embedding 维度"),
        SystemConfigItem(key="RERANKER_ENABLED", value=settings.reranker_enabled, description="是否启用 Reranker"),
        SystemConfigItem(key="RERANKER_PROVIDER", value=settings.reranker_provider, description="Reranker Provider"),
        SystemConfigItem(key="LLM_BASE_URL", value=settings.llm_base_url, description="OpenAI-Compatible Base URL"),
        SystemConfigItem(key="LLM_MODEL", value=settings.llm_model, description="LLM 模型"),
        SystemConfigItem(key="LLM_API_KEY", value=mask_secret(settings.llm_api_key), description="LLM API Key", secret=True),
        SystemConfigItem(key="OBSERVABILITY_DEFAULT_CLUSTER", value=settings.observability_default_cluster, description="默认观测集群"),
        SystemConfigItem(
            key="OBSERVABILITY_DEFAULT_NAMESPACE",
            value=settings.observability_default_namespace,
            description="默认观测命名空间",
        ),
        SystemConfigItem(key="PROMETHEUS_URL", value=settings.prometheus_url, description="Prometheus 地址"),
        SystemConfigItem(key="PROMETHEUS_TOKEN", value=mask_secret(settings.prometheus_token), description="Prometheus Token", secret=True),
        SystemConfigItem(key="LOKI_URL", value=settings.loki_url, description="Loki 地址"),
        SystemConfigItem(key="LOKI_TOKEN", value=mask_secret(settings.loki_token), description="Loki Token", secret=True),
        SystemConfigItem(key="ALERTMANAGER_URL", value=settings.alertmanager_url, description="Alertmanager 地址"),
        SystemConfigItem(
            key="ALERTMANAGER_TOKEN",
            value=mask_secret(settings.alertmanager_token),
            description="Alertmanager Token",
            secret=True,
        ),
        SystemConfigItem(
            key="DASHSCOPE_API_KEY",
            value=mask_secret(settings.dashscope_api_key),
            description="DashScope API Key",
            secret=True,
        ),
        SystemConfigItem(key="CORS_ORIGINS", value=settings.cors_origins, description="允许访问的前端源"),
    ]
    return success_response(
        [item.model_dump() for item in items],
        request_id=getattr(request.state, "request_id", None),
    )


def build_audit_log_statement(
    *,
    action: str | None = None,
    resource_type: str | None = None,
    user_id: str | None = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
):
    statement = select(AuditLog, User.username).outerjoin(User, AuditLog.user_id == User.id)
    if action:
        statement = statement.where(AuditLog.action.ilike(f"%{action}%"))
    if resource_type:
        statement = statement.where(AuditLog.resource_type == resource_type)
    if user_id:
        statement = statement.where(AuditLog.user_id == user_id)
    if created_from:
        statement = statement.where(AuditLog.created_at >= created_from)
    if created_to:
        statement = statement.where(AuditLog.created_at <= created_to)
    return statement


async def query_audit_log_page(
    db: DbSession,
    *,
    action: str | None = None,
    resource_type: str | None = None,
    user_id: str | None = None,
    risk_level: str | None = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PageResponse[AuditLogItem]:
    normalized_page, normalized_size = normalize_pagination(page, page_size)
    offset = page_offset(normalized_page, normalized_size)
    statement = build_audit_log_statement(
        action=action,
        resource_type=resource_type,
        user_id=user_id,
        created_from=created_from,
        created_to=created_to,
    )

    if risk_level:
        result = await db.execute(statement.order_by(AuditLog.created_at.desc()).limit(10000))
        all_items = [to_audit_log_item(log, username) for log, username in result.all()]
        filtered_items = [item for item in all_items if item.risk_level == risk_level]
        page_items = filtered_items[offset : offset + normalized_size]
        return build_page_response(
            [item.model_dump() for item in page_items],
            total=len(filtered_items),
            page=normalized_page,
            page_size=normalized_size,
        )

    count_result = await db.execute(select(func.count()).select_from(statement.subquery()))
    total = int(count_result.scalar_one())
    result = await db.execute(statement.order_by(AuditLog.created_at.desc()).offset(offset).limit(normalized_size))
    items = [to_audit_log_item(log, username) for log, username in result.all()]
    return build_page_response(
        [item.model_dump() for item in items],
        total=total,
        page=normalized_page,
        page_size=normalized_size,
    )


async def query_audit_log_items(
    db: DbSession,
    *,
    action: str | None = None,
    resource_type: str | None = None,
    user_id: str | None = None,
    risk_level: str | None = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[AuditLogItem]:
    statement = build_audit_log_statement(
        action=action,
        resource_type=resource_type,
        user_id=user_id,
        created_from=created_from,
        created_to=created_to,
    ).order_by(AuditLog.created_at.desc())
    fetch_limit = min(10000, max(limit + offset, limit) if risk_level else limit)
    result = await db.execute(statement.offset(0 if risk_level else offset).limit(fetch_limit))
    items = [
        to_audit_log_item(log, username)
        for log, username in result.all()
    ]
    if risk_level:
        items = [item for item in items if item.risk_level == risk_level]
        return items[offset : offset + limit]
    return items[:limit]


def to_audit_log_item(log: AuditLog, username: str | None) -> AuditLogItem:
    return AuditLogItem(
        id=log.id,
        user_id=log.user_id,
        username=username,
        action=log.action,
        risk_level=audit_risk_level(log.action, log.resource_type),
        resource_type=log.resource_type,
        resource_id=log.resource_id,
        detail=redact_sensitive_data(log.detail),
        ip_address=log.ip_address,
        created_at=log.created_at,
    )


async def build_system_health(db: DbSession, *, deep: bool = True) -> SystemHealthDetail:
    settings = get_settings()
    if deep:
        components = [
            await check_postgres(db),
            await check_redis(settings.redis_url),
            await check_milvus(settings),
            await check_minio(settings.minio_health_url, enabled=settings.vector_store_provider == "milvus"),
            await check_llm(settings),
            await check_mcp(db),
        ]
    else:
        components = [
            quick_component_ok("Backend", "Dashboard 快速检查"),
            await check_postgres(db),
            await check_mcp(db),
        ]
    status = aggregate_status(components)
    return SystemHealthDetail(
        status=status,
        service="superbiz-backend",
        environment=settings.app_env,
        app_name=settings.app_name,
        checked_at=datetime.now(UTC).isoformat(),
        components=components,
    )


async def check_postgres(db: DbSession) -> HealthComponent:
    started_at = time.perf_counter()
    try:
        await db.execute(text("SELECT 1"))
        return component_ok("PostgreSQL", "连接正常", started_at)
    except Exception as exc:
        return component_danger("PostgreSQL", f"连接失败: {exc}", started_at)


async def check_redis(redis_url: str) -> HealthComponent:
    started_at = time.perf_counter()
    client = Redis.from_url(redis_url, socket_connect_timeout=2, socket_timeout=2)
    try:
        await client.ping()
        return component_ok("Redis", "连接正常", started_at)
    except Exception as exc:
        return component_warn("Redis", f"连接失败: {exc}", started_at)
    finally:
        await client.aclose()


async def check_milvus(settings) -> HealthComponent:
    started_at = time.perf_counter()
    if settings.vector_store_provider != "milvus":
        return component_warn("Milvus", "当前使用 local 向量库，Milvus 未启用", started_at)
    alias = "health"
    try:
        connections.connect(
            alias=alias,
            host=settings.milvus_host,
            port=str(settings.milvus_port),
            timeout=2.0,
        )
        collections = utility.list_collections(using=alias)
        return component_ok("Milvus", "连接正常", started_at, {"collections": collections})
    except Exception as exc:
        message = str(exc)
        if "Proxy is not ready yet" in message or "please wait" in message:
            return component_warn("Milvus", "Milvus 正在启动，Proxy 尚未就绪，请稍后刷新", started_at)
        return component_danger("Milvus", f"连接失败: {exc}", started_at)
    finally:
        if connections.has_connection(alias):
            connections.disconnect(alias)


async def check_minio(url: str, *, enabled: bool) -> HealthComponent:
    started_at = time.perf_counter()
    if not enabled:
        return component_warn("MinIO", "Milvus 未启用，跳过 MinIO 检查", started_at)
    try:
        async with httpx.AsyncClient(timeout=2) as client:
            response = await client.get(url)
        if response.status_code < 400:
            return component_ok("MinIO", "健康检查通过", started_at, {"status_code": response.status_code})
        return component_warn("MinIO", f"健康检查返回 {response.status_code}", started_at)
    except Exception as exc:
        return component_warn("MinIO", f"连接失败: {exc}", started_at)


async def check_llm(settings) -> HealthComponent:
    started_at = time.perf_counter()
    api_key = settings.llm_api_key or settings.dashscope_api_key
    if not api_key:
        return component_warn("LLM", "未配置 API Key", started_at)
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            response = await client.get(
                f"{settings.llm_base_url.rstrip('/')}/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
        if response.status_code < 400:
            return component_ok("LLM", "模型服务可访问", started_at, {"model": settings.llm_model})
        return component_warn("LLM", f"模型服务返回 {response.status_code}", started_at, {"model": settings.llm_model})
    except Exception as exc:
        return component_warn("LLM", f"模型服务检查失败: {exc}", started_at, {"model": settings.llm_model})


async def check_mcp(db: DbSession) -> HealthComponent:
    started_at = time.perf_counter()
    total_result = await db.execute(select(func.count(MCPServer.id)))
    total = int(total_result.scalar_one())
    if total == 0:
        return component_warn("MCP", "未注册 MCP Server", started_at)
    online_result = await db.execute(select(func.count(MCPServer.id)).where(MCPServer.status == "online"))
    offline_result = await db.execute(select(func.count(MCPServer.id)).where(MCPServer.status == "offline"))
    unknown_result = await db.execute(select(func.count(MCPServer.id)).where(MCPServer.status == "unknown"))
    online = int(online_result.scalar_one())
    offline = int(offline_result.scalar_one())
    unknown = int(unknown_result.scalar_one())
    detail = {"total": total, "online": online, "offline": offline, "unknown": unknown}
    if offline:
        return component_danger("MCP", f"{offline} 个 MCP Server 离线", started_at, detail)
    if unknown:
        return component_warn("MCP", f"{unknown} 个 MCP Server 未检查", started_at, detail)
    return component_ok("MCP", f"{online}/{total} 个 MCP Server 在线", started_at, detail)


async def build_dashboard_metrics(db: DbSession) -> list[DashboardMetric]:
    knowledge_count = await count_rows(db, KnowledgeBase.id)
    document_count = await count_rows(db, Document.id)
    chunk_count = await count_rows(db, DocumentChunk.id)
    agent_run_count = await count_rows(db, AgentRun.id)
    aiops_count = await count_rows(db, AIOpsDiagnosisTask.id)
    aiops_running = await count_rows(db, AIOpsDiagnosisTask.id, AIOpsDiagnosisTask.status == "running")
    indexed_documents = await count_rows(db, Document.id, Document.index_status == "indexed")
    indexed_rate = round(indexed_documents / document_count * 100, 1) if document_count else 0
    return [
        DashboardMetric(label="知识库", value=knowledge_count, trend=f"{document_count} 个文档", tone="emerald"),
        DashboardMetric(label="文档片段", value=chunk_count, trend=f"{indexed_rate}% 文档已索引", tone="blue"),
        DashboardMetric(label="Agent 运行", value=agent_run_count, trend="累计运行次数", tone="violet"),
        DashboardMetric(label="诊断任务", value=aiops_count, trend=f"{aiops_running} 个进行中", tone="amber"),
    ]


async def build_recent_tasks(db: DbSession) -> list[DashboardTaskItem]:
    standard_result = await db.execute(select(Task).order_by(Task.created_at.desc()).limit(5))
    aiops_result = await db.execute(select(AIOpsDiagnosisTask).order_by(AIOpsDiagnosisTask.created_at.desc()).limit(5))
    items = [
        DashboardTaskItem(
            id=task.id,
            title=task.title,
            task_type=task.task_type,
            status=task.status,
            progress=task.progress,
            created_at=task.created_at,
        )
        for task in standard_result.scalars().all()
    ]
    items.extend(
        DashboardTaskItem(
            id=task.id,
            title=f"AIOps 诊断: {task.service_name} / {task.alert_name}",
            task_type="aiops_diagnosis",
            status=task.status,
            progress=0 if task.status == "pending" else 50 if task.status == "running" else 100,
            created_at=task.created_at,
        )
        for task in aiops_result.scalars().all()
    )
    items.sort(key=lambda item: item.created_at, reverse=True)
    return items[:6]


async def build_recent_tool_calls(db: DbSession) -> list[DashboardToolCallItem]:
    result = await db.execute(select(ToolCallLog).order_by(ToolCallLog.created_at.desc()).limit(6))
    return [
        DashboardToolCallItem(
            tool_name=item.tool_name,
            server_name=item.server_name,
            status=item.status,
            duration_ms=item.duration_ms,
            created_at=item.created_at,
        )
        for item in result.scalars().all()
    ]


async def build_knowledge_distribution(db: DbSession) -> list[dict[str, Any]]:
    result = await db.execute(
        select(KnowledgeBase.name, func.count(Document.id))
        .outerjoin(Document, Document.knowledge_base_id == KnowledgeBase.id)
        .group_by(KnowledgeBase.id, KnowledgeBase.name)
        .order_by(func.count(Document.id).desc())
        .limit(8)
    )
    return [{"name": name, "value": int(count)} for name, count in result.all()]


async def build_agent_run_stats(db: DbSession) -> list[dict[str, Any]]:
    result = await db.execute(
        select(Agent.name, Agent.code, Agent.status, func.count(AgentRun.id), func.max(AgentRun.created_at))
        .outerjoin(AgentRun, AgentRun.agent_id == Agent.id)
        .group_by(Agent.id, Agent.name, Agent.code, Agent.status)
        .order_by(Agent.created_at.asc())
    )
    return [
        {
            "name": name,
            "code": code,
            "status": status,
            "run_count": int(run_count),
            "last_run_at": last_run_at.isoformat() if last_run_at else None,
        }
        for name, code, status, run_count, last_run_at in result.all()
    ]


async def build_aiops_summary(db: DbSession) -> dict[str, Any]:
    total = await count_rows(db, AIOpsDiagnosisTask.id)
    success = await count_rows(db, AIOpsDiagnosisTask.id, AIOpsDiagnosisTask.status == "success")
    failed = await count_rows(db, AIOpsDiagnosisTask.id, AIOpsDiagnosisTask.status == "failed")
    running = await count_rows(db, AIOpsDiagnosisTask.id, AIOpsDiagnosisTask.status == "running")
    latest_result = await db.execute(select(AIOpsDiagnosisTask).order_by(AIOpsDiagnosisTask.created_at.desc()).limit(1))
    latest = latest_result.scalar_one_or_none()
    return {
        "total": total,
        "success": success,
        "failed": failed,
        "running": running,
        "success_rate": round(success / total * 100, 1) if total else 0,
        "latest": {
            "id": latest.id,
            "cluster": latest.cluster,
            "namespace": latest.namespace,
            "service_name": latest.service_name,
            "alert_name": latest.alert_name,
            "status": latest.status,
            "evidence_count": len(latest.evidence),
            "created_at": latest.created_at.isoformat(),
        }
        if latest
        else None,
    }


async def count_rows(db: DbSession, column, *conditions) -> int:
    statement = select(func.count(column))
    for condition in conditions:
        statement = statement.where(condition)
    result = await db.execute(statement)
    return int(result.scalar_one())


def component_ok(name: str, message: str, started_at: float, detail: dict[str, Any] | None = None) -> HealthComponent:
    return HealthComponent(name=name, status="ok", message=message, latency_ms=elapsed_ms(started_at), detail=detail or {})


def component_warn(name: str, message: str, started_at: float, detail: dict[str, Any] | None = None) -> HealthComponent:
    return HealthComponent(name=name, status="warn", message=message, latency_ms=elapsed_ms(started_at), detail=detail or {})


def component_danger(name: str, message: str, started_at: float, detail: dict[str, Any] | None = None) -> HealthComponent:
    return HealthComponent(
        name=name,
        status="danger",
        message=message,
        latency_ms=elapsed_ms(started_at),
        detail=detail or {},
    )


def quick_component_ok(name: str, message: str, detail: dict[str, Any] | None = None) -> HealthComponent:
    return HealthComponent(name=name, status="ok", message=message, latency_ms=0, detail=detail or {})


def elapsed_ms(started_at: float) -> int:
    return int((time.perf_counter() - started_at) * 1000)


def aggregate_status(components: list[HealthComponent]) -> str:
    statuses = {item.status for item in components}
    if "danger" in statuses:
        return "danger"
    if "warn" in statuses:
        return "warn"
    return "ok"


def mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 10:
        return "***"
    return f"{value[:6]}***{value[-4:]}"
