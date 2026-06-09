from __future__ import annotations

from collections.abc import Sequence

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models import AgentRun, AIOpsDiagnosisTask, Task, ToolCallLog


HTTP_REQUESTS_TOTAL = Counter(
    "superbiz_http_requests_total",
    "Total HTTP requests.",
    ("method", "path", "status_code"),
)
HTTP_REQUEST_ERRORS_TOTAL = Counter(
    "superbiz_http_request_errors_total",
    "Total HTTP requests with status code >= 500.",
    ("method", "path", "status_code"),
)
HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "superbiz_http_request_duration_seconds",
    "HTTP request latency in seconds.",
    ("method", "path", "status_code"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)

TASKS_TOTAL = Gauge(
    "superbiz_tasks_total",
    "Current count of standard tasks by type and status.",
    ("task_type", "status"),
)
AGENT_RUNS_TOTAL = Gauge(
    "superbiz_agent_runs_total",
    "Current count of Agent runs by status.",
    ("status",),
)
AGENT_TOKENS_TOTAL = Gauge(
    "superbiz_agent_tokens_total",
    "Estimated Agent tokens recorded in AgentRun rows.",
    ("kind",),
)
AGENT_ESTIMATED_COST_TOTAL = Gauge(
    "superbiz_agent_estimated_cost_total",
    "Estimated LLM cost recorded in AgentRun rows.",
)
MCP_TOOL_CALLS_TOTAL = Gauge(
    "superbiz_mcp_tool_calls_total",
    "Current count of MCP tool calls by status.",
    ("status",),
)
MCP_TOOL_CALL_DURATION_MS_AVG = Gauge(
    "superbiz_mcp_tool_call_duration_ms_avg",
    "Average MCP tool call duration in milliseconds.",
)
AIOPS_TASKS_TOTAL = Gauge(
    "superbiz_aiops_tasks_total",
    "Current count of AIOps diagnosis tasks by status.",
    ("status",),
)


def normalize_route_path(request) -> str:
    """Return a low-cardinality route path for metrics labels."""
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    return path or request.url.path


def record_http_request(*, method: str, path: str, status_code: int, duration_seconds: float) -> None:
    """Record one HTTP request in the in-process Prometheus counters."""
    status = str(status_code)
    HTTP_REQUESTS_TOTAL.labels(method=method, path=path, status_code=status).inc()
    HTTP_REQUEST_DURATION_SECONDS.labels(method=method, path=path, status_code=status).observe(duration_seconds)
    if status_code >= 500:
        HTTP_REQUEST_ERRORS_TOTAL.labels(method=method, path=path, status_code=status).inc()


async def refresh_database_metrics(db: AsyncSession) -> None:
    """Refresh database-backed gauges before rendering Prometheus metrics."""
    await refresh_grouped_count_metric(db, TASKS_TOTAL, Task, (Task.task_type, Task.status), ("unknown", "unknown"))
    await refresh_grouped_count_metric(db, AGENT_RUNS_TOTAL, AgentRun, (AgentRun.status,), ("unknown",))
    await refresh_grouped_count_metric(db, MCP_TOOL_CALLS_TOTAL, ToolCallLog, (ToolCallLog.status,), ("unknown",))
    await refresh_grouped_count_metric(db, AIOPS_TASKS_TOTAL, AIOpsDiagnosisTask, (AIOpsDiagnosisTask.status,), ("unknown",))

    token_result = await db.execute(
        select(
            func.coalesce(func.sum(AgentRun.input_tokens), 0),
            func.coalesce(func.sum(AgentRun.output_tokens), 0),
            func.coalesce(func.sum(AgentRun.total_tokens), 0),
            func.coalesce(func.sum(AgentRun.estimated_cost), 0),
        )
    )
    input_tokens, output_tokens, total_tokens, estimated_cost = token_result.one()
    AGENT_TOKENS_TOTAL.labels(kind="input").set(float(input_tokens or 0))
    AGENT_TOKENS_TOTAL.labels(kind="output").set(float(output_tokens or 0))
    AGENT_TOKENS_TOTAL.labels(kind="total").set(float(total_tokens or 0))
    AGENT_ESTIMATED_COST_TOTAL.set(float(estimated_cost or 0))

    duration_result = await db.execute(
        select(func.avg(ToolCallLog.duration_ms)).where(ToolCallLog.duration_ms.is_not(None))
    )
    MCP_TOOL_CALL_DURATION_MS_AVG.set(float(duration_result.scalar_one() or 0))


async def refresh_grouped_count_metric(
    db: AsyncSession,
    metric: Gauge,
    model,
    columns: Sequence,
    empty_labels: tuple[str, ...],
) -> None:
    statement = select(*columns, func.count()).group_by(*columns)
    result = await db.execute(statement)
    rows = result.all()
    if not rows:
        metric.labels(*empty_labels).set(0)
        return
    for row in rows:
        *labels, count = row
        metric.labels(*(str(label or "unknown") for label in labels)).set(int(count))


async def render_prometheus_metrics(db: AsyncSession) -> bytes:
    """Render all current metrics in Prometheus text format."""
    await refresh_database_metrics(db)
    return generate_latest()
