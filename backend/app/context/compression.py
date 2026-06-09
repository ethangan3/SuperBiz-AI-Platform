from __future__ import annotations

import json
from typing import Any


def compact_json(value: Any, max_chars: int = 4000) -> str:
    text = json.dumps(value, ensure_ascii=False, default=str)
    if len(text) <= max_chars:
        return text
    marker = "...[truncated]"
    if max_chars <= len(marker):
        return text[:max_chars]
    return text[: max_chars - len(marker)] + marker


def truncate_string(value: Any, max_chars: int = 500) -> Any:
    """Return a shortened string value while preserving non-string objects."""
    if not isinstance(value, str) or len(value) <= max_chars:
        return value
    marker = "...[truncated]"
    if max_chars <= len(marker):
        return value[:max_chars]
    return value[: max_chars - len(marker)] + marker


def truncate_log_item(item: Any, max_chars: int = 500) -> Any:
    """Trim large log message fields before they enter prompt context."""
    if isinstance(item, dict):
        return {key: truncate_string(value, max_chars=max_chars) for key, value in item.items()}
    return truncate_string(str(item), max_chars=max_chars)


def compress_prometheus_result(result: dict[str, Any]) -> dict[str, Any]:
    """Compress Prometheus-like metric payloads for prompt context."""
    payload = result.get("raw") if isinstance(result.get("raw"), dict) else result
    points = payload.get("points") or payload.get("values") or []
    sample = points[-8:] if isinstance(points, list) else points
    return {
        "source": payload.get("source") or result.get("source") or "prometheus",
        "query": payload.get("query"),
        "metric_name": payload.get("metric_name"),
        "service_name": payload.get("service_name"),
        "time_range": payload.get("time_range"),
        "latest": payload.get("latest"),
        "max": payload.get("max"),
        "avg": payload.get("avg"),
        "sample_points": sample,
        "summary": payload.get("summary") or result.get("summary"),
    }


def compress_loki_result(result: dict[str, Any]) -> dict[str, Any]:
    """Compress Loki logs by preserving counts, filters and a small sample."""
    payload = result.get("raw") if isinstance(result.get("raw"), dict) else result
    logs = payload.get("logs") or payload.get("items") or []
    sample = [truncate_log_item(item) for item in logs[:5]] if isinstance(logs, list) else []
    patterns: dict[str, int] = {}
    for item in sample:
        message = str(item.get("message") or item) if isinstance(item, dict) else str(item)
        key = message[:80]
        patterns[key] = patterns.get(key, 0) + 1
    return {
        "source": payload.get("source") or result.get("source") or "loki",
        "query": payload.get("query"),
        "service_name": payload.get("service_name"),
        "time_range": payload.get("time_range"),
        "keyword": payload.get("keyword"),
        "level": payload.get("level"),
        "count": payload.get("count", len(logs) if isinstance(logs, list) else None),
        "top_patterns": [{"pattern": key, "count": value} for key, value in patterns.items()],
        "samples": sample,
        "summary": payload.get("summary") or result.get("summary"),
    }


def compress_alertmanager_result(result: dict[str, Any]) -> dict[str, Any]:
    """Compress Alertmanager alerts and silence payloads."""
    payload = result.get("raw") if isinstance(result.get("raw"), dict) else result
    alerts = payload.get("alerts") or payload.get("items") or []
    sample = alerts[:8] if isinstance(alerts, list) else []
    return {
        "source": payload.get("source") or result.get("source") or "alertmanager",
        "service_name": payload.get("service_name"),
        "alert_name": payload.get("alert_name"),
        "time_range": payload.get("time_range"),
        "count": payload.get("count", len(alerts) if isinstance(alerts, list) else None),
        "alerts": sample,
        "summary": payload.get("summary") or result.get("summary"),
    }


def compress_generic_tool_result(result: dict[str, Any]) -> dict[str, Any]:
    """Compress arbitrary tool results without passing large raw payloads to the model."""
    source = str(result.get("source") or result.get("tool_name") or "").lower()
    if "prometheus" in source or result.get("metric_name"):
        return compress_prometheus_result(result)
    if "loki" in source or result.get("logs"):
        return compress_loki_result(result)
    if "alert" in source or result.get("alerts"):
        return compress_alertmanager_result(result)
    return {
        "source": result.get("source") or result.get("tool_name") or "tool",
        "summary": result.get("summary"),
        "preview": compact_json(result, max_chars=2000),
    }
