from __future__ import annotations

from typing import Any

import httpx

from backend.app.services.observability.common import (
    ObservabilityConfig,
    label_selector,
    normalize_scope,
    standard_result,
    time_range_bounds,
    unix_nanoseconds,
)


class LokiClient:
    def __init__(self, config: ObservabilityConfig) -> None:
        self.config = config

    async def query_logs(
        self,
        *,
        service_name: str,
        time_range: dict[str, Any] | None = None,
        keyword: str | None = None,
        level: str | None = None,
        limit: int = 50,
        cluster: str | None = None,
        namespace: str | None = None,
        query: str | None = None,
    ) -> dict[str, Any]:
        cluster, namespace = normalize_scope(cluster=cluster, namespace=namespace, config=self.config)
        logql = query or build_logql(
            service_name=service_name,
            cluster=cluster,
            namespace=namespace,
            keyword=keyword,
            level=level,
        )
        start, end = time_range_bounds(time_range)
        params: dict[str, Any] = {"query": logql, "limit": limit, "direction": "backward"}
        if start is not None:
            params["start"] = unix_nanoseconds(start)
        if end is not None:
            params["end"] = unix_nanoseconds(end)
        payload = await self._request_json("/loki/api/v1/query_range", params)
        logs = extract_logs(payload)
        severity = "warning" if logs else "info"
        if level and level.upper() in {"ERROR", "CRITICAL", "FATAL"} and logs:
            severity = "critical"
        return standard_result(
            source="loki",
            severity=severity,
            summary=f"{service_name} matched {len(logs)} log lines",
            raw=payload,
            service_name=service_name,
            cluster=cluster,
            namespace=namespace,
            query=logql,
            keyword=keyword,
            level=level,
            count=len(logs),
            logs=logs,
        )

    async def query_error_logs(
        self,
        *,
        service_name: str,
        time_range: dict[str, Any] | None = None,
        limit: int = 50,
        cluster: str | None = None,
        namespace: str | None = None,
    ) -> dict[str, Any]:
        return await self.query_logs(
            service_name=service_name,
            time_range=time_range,
            level="ERROR",
            limit=limit,
            cluster=cluster,
            namespace=namespace,
        )

    async def query_trace_related_logs(
        self,
        *,
        trace_id: str,
        service_name: str | None = None,
        time_range: dict[str, Any] | None = None,
        limit: int = 100,
        cluster: str | None = None,
        namespace: str | None = None,
    ) -> dict[str, Any]:
        return await self.query_logs(
            service_name=service_name or "",
            time_range=time_range,
            keyword=trace_id,
            limit=limit,
            cluster=cluster,
            namespace=namespace,
            query=None if service_name else f'{{job=~".+"}} |= "{trace_id}"',
        )

    async def _request_json(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        base_url = self.config.require_base_url("Loki")
        async with httpx.AsyncClient(
            base_url=base_url,
            headers=self.config.request_headers(),
            timeout=self.config.timeout_seconds,
        ) as client:
            response = await client.get(path, params={key: value for key, value in params.items() if value is not None})
            response.raise_for_status()
            payload = response.json()
        if payload.get("status") not in (None, "success"):
            raise RuntimeError(f"Loki query failed: {payload}")
        return payload


def build_logql(
    *,
    service_name: str,
    cluster: str | None,
    namespace: str | None,
    keyword: str | None,
    level: str | None,
) -> str:
    selector = label_selector({"cluster": cluster, "namespace": namespace, "service": service_name})
    if not selector:
        selector = '{job=~".+"}'
    filters = []
    if level:
        filters.append(f'|= "{level.upper()}"')
    if keyword:
        filters.append(f'|= "{keyword}"')
    return " ".join([selector, *filters])


def extract_logs(payload: dict[str, Any]) -> list[dict[str, Any]]:
    result = payload.get("data", {}).get("result", [])
    logs: list[dict[str, Any]] = []
    for stream in result:
        labels = stream.get("stream", {})
        for value in stream.get("values", []) or []:
            if not isinstance(value, list) or len(value) < 2:
                continue
            logs.append({"timestamp": value[0], "message": value[1], "labels": labels})
    return logs
