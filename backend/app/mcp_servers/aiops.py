from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from typing import Any

from mcp.server.fastmcp import FastMCP

from backend.app.services.observability import standard_result


mcp = FastMCP(
    "superbiz-aiops",
    instructions="SuperBiz local AIOps MCP server for logs, metrics and alerts.",
)


NOW = datetime(2026, 5, 25, 16, 0, tzinfo=UTC)

ALERTS = [
    {
        "service_name": "payment-api",
        "alert_name": "CPUHigh",
        "severity": "critical",
        "message": "payment-api p95 CPU usage exceeded 88% for 12 minutes.",
        "started_at": (NOW - timedelta(minutes=18)).isoformat(),
        "labels": {"cluster": "prod-cn", "pod": "payment-api-7f9c9d"},
    },
    {
        "service_name": "payment-api",
        "alert_name": "ErrorRateHigh",
        "severity": "warning",
        "message": "HTTP 5xx error rate rose above 4%.",
        "started_at": (NOW - timedelta(minutes=11)).isoformat(),
        "labels": {"cluster": "prod-cn", "route": "/checkout"},
    },
    {
        "service_name": "order-worker",
        "alert_name": "QueueBacklog",
        "severity": "warning",
        "message": "Order queue backlog is increasing faster than drain rate.",
        "started_at": (NOW - timedelta(minutes=30)).isoformat(),
        "labels": {"cluster": "prod-cn", "queue": "order-created"},
    },
]

METRICS = {
    "payment-api": {
        "cpu_usage": [61, 68, 74, 83, 91, 94, 92, 88],
        "memory_usage": [54, 55, 57, 59, 60, 61, 61, 62],
        "p95_latency_ms": [188, 205, 260, 410, 680, 720, 640, 520],
        "error_rate": [0.2, 0.4, 0.9, 2.3, 4.8, 5.1, 3.9, 2.6],
    },
    "order-worker": {
        "cpu_usage": [35, 38, 41, 42, 43, 45, 44, 43],
        "memory_usage": [49, 51, 52, 53, 55, 58, 60, 63],
        "queue_backlog": [120, 180, 260, 410, 690, 930, 1120, 1260],
        "error_rate": [0.1, 0.1, 0.2, 0.2, 0.3, 0.3, 0.2, 0.2],
    },
}

LOGS = [
    {
        "service_name": "payment-api",
        "level": "WARN",
        "timestamp": (NOW - timedelta(minutes=16)).isoformat(),
        "message": "CPU throttling detected on pod payment-api-7f9c9d, throttled_periods=73",
        "trace_id": "pay-8841",
    },
    {
        "service_name": "payment-api",
        "level": "ERROR",
        "timestamp": (NOW - timedelta(minutes=13)).isoformat(),
        "message": "Checkout request failed: upstream inventory timeout after 3000ms",
        "trace_id": "pay-9132",
    },
    {
        "service_name": "payment-api",
        "level": "ERROR",
        "timestamp": (NOW - timedelta(minutes=10)).isoformat(),
        "message": "Connection pool exhausted for redis-cache, active=128 idle=0",
        "trace_id": "pay-9260",
    },
    {
        "service_name": "payment-api",
        "level": "INFO",
        "timestamp": (NOW - timedelta(minutes=7)).isoformat(),
        "message": "Autoscaler added 2 replicas, desired_replicas=8",
        "trace_id": "pay-9330",
    },
    {
        "service_name": "order-worker",
        "level": "WARN",
        "timestamp": (NOW - timedelta(minutes=28)).isoformat(),
        "message": "Queue backlog above threshold, lag=930 messages",
        "trace_id": "ord-2107",
    },
    {
        "service_name": "order-worker",
        "level": "INFO",
        "timestamp": (NOW - timedelta(minutes=20)).isoformat(),
        "message": "Consumer batch size reduced due to downstream rate limit",
        "trace_id": "ord-2188",
    },
]


def _time_range_label(time_range: dict[str, Any] | None) -> str:
    if not time_range:
        return "latest"
    start = time_range.get("start") or time_range.get("from") or "-"
    end = time_range.get("end") or time_range.get("to") or "-"
    return f"{start} ~ {end}"


@mcp.tool(
    description="Query active and recent alerts for a service within a time range.",
    structured_output=True,
)
def query_alerts(
    service_name: str,
    time_range: dict[str, Any] | None = None,
    cluster: str | None = None,
    namespace: str | None = None,
) -> dict[str, Any]:
    matched = [item for item in ALERTS if item["service_name"] == service_name]
    payload = {
        "service_name": service_name,
        "cluster": cluster,
        "namespace": namespace,
        "time_range": _time_range_label(time_range),
        "count": len(matched),
        "alerts": matched,
    }
    return standard_result(
        source="local-aiops-mcp",
        severity="critical" if any(item.get("severity") == "critical" for item in matched) else "info",
        summary=f"发现 {len(matched)} 条相关告警",
        raw=payload,
        **payload,
    )


@mcp.tool(
    description="Query a time-series metric for a service. Common metrics: cpu_usage, memory_usage, p95_latency_ms, error_rate, queue_backlog.",
    structured_output=True,
)
def query_metrics(
    service_name: str,
    metric_name: str,
    time_range: dict[str, Any] | None = None,
    cluster: str | None = None,
    namespace: str | None = None,
) -> dict[str, Any]:
    points = METRICS.get(service_name, {}).get(metric_name, [])
    latest = points[-1] if points else None
    maximum = max(points) if points else None
    average = round(sum(points) / len(points), 2) if points else None
    severity = "info"
    if metric_name == "cpu_usage" and isinstance(maximum, (int, float)) and maximum >= 90:
        severity = "critical"
    elif metric_name == "error_rate" and isinstance(maximum, (int, float)) and maximum >= 5:
        severity = "critical"
    elif metric_name == "p95_latency_ms" and isinstance(maximum, (int, float)) and maximum >= 500:
        severity = "warning"
    payload = {
        "service_name": service_name,
        "metric_name": metric_name,
        "cluster": cluster,
        "namespace": namespace,
        "time_range": _time_range_label(time_range),
        "unit": "%" if metric_name in {"cpu_usage", "memory_usage", "error_rate"} else "count/ms",
        "points": points,
        "latest": latest,
        "max": maximum,
        "avg": average,
    }
    return standard_result(
        source="local-aiops-mcp",
        severity=severity,
        summary=f"{metric_name} 最新值 {latest}，最大值 {maximum}，均值 {average}",
        raw=payload,
        **payload,
    )


@mcp.tool(
    description="Search service logs by keyword and level for a time range.",
    structured_output=True,
)
def query_logs(
    service_name: str,
    time_range: dict[str, Any] | None = None,
    keyword: str | None = None,
    level: str | None = None,
    limit: int = 20,
    cluster: str | None = None,
    namespace: str | None = None,
) -> dict[str, Any]:
    keyword_normalized = keyword.lower() if keyword else None
    level_normalized = level.upper() if level else None
    matched = []
    for item in LOGS:
        if item["service_name"] != service_name:
            continue
        if level_normalized and item["level"] != level_normalized:
            continue
        if keyword_normalized and keyword_normalized not in item["message"].lower():
            continue
        matched.append(item)

    payload = {
        "service_name": service_name,
        "cluster": cluster,
        "namespace": namespace,
        "time_range": _time_range_label(time_range),
        "keyword": keyword,
        "level": level,
        "count": len(matched[:limit]),
        "logs": matched[:limit],
    }
    return standard_result(
        source="local-aiops-mcp",
        severity="critical" if level_normalized == "ERROR" and matched else "info",
        summary=f"匹配 {len(matched[:limit])} 条日志",
        raw=payload,
        **payload,
    )


def main() -> None:
    transport = os.getenv("SUPERBIZ_LOCAL_MCP_TRANSPORT", "stdio")
    if transport == "streamable_http":
        transport = "streamable-http"
    mcp.run(transport=transport)  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
