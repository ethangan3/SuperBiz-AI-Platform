from __future__ import annotations

from typing import Any

import httpx

from backend.app.services.observability.common import (
    ObservabilityConfig,
    label_selector,
    normalize_scope,
    safe_float,
    standard_result,
    summarize_numbers,
    time_range_bounds,
    unix_seconds,
)


class PrometheusClient:
    def __init__(self, config: ObservabilityConfig) -> None:
        self.config = config

    async def query_metrics(
        self,
        *,
        service_name: str,
        metric_name: str,
        time_range: dict[str, Any] | None = None,
        cluster: str | None = None,
        namespace: str | None = None,
        query: str | None = None,
    ) -> dict[str, Any]:
        cluster, namespace = normalize_scope(cluster=cluster, namespace=namespace, config=self.config)
        promql = query or build_promql(metric_name, service_name=service_name, cluster=cluster, namespace=namespace)
        payload = await self._request_json("/api/v1/query", {"query": promql})
        values = extract_values(payload)
        stats = summarize_numbers(values)
        severity = metric_severity(metric_name, stats["max"])
        return standard_result(
            source="prometheus",
            severity=severity,
            summary=metric_summary(metric_name, service_name, stats),
            raw=payload,
            service_name=service_name,
            metric_name=metric_name,
            query=promql,
            cluster=cluster,
            namespace=namespace,
            value_count=len(values),
            **stats,
        )

    async def query_range_metrics(
        self,
        *,
        service_name: str,
        metric_name: str,
        time_range: dict[str, Any] | None = None,
        cluster: str | None = None,
        namespace: str | None = None,
        query: str | None = None,
        step: str = "60s",
    ) -> dict[str, Any]:
        cluster, namespace = normalize_scope(cluster=cluster, namespace=namespace, config=self.config)
        start, end = time_range_bounds(time_range)
        promql = query or build_promql(metric_name, service_name=service_name, cluster=cluster, namespace=namespace)
        params: dict[str, Any] = {"query": promql, "step": step}
        if start is not None:
            params["start"] = unix_seconds(start)
        if end is not None:
            params["end"] = unix_seconds(end)
        payload = await self._request_json("/api/v1/query_range", params)
        values = extract_values(payload)
        stats = summarize_numbers(values)
        severity = metric_severity(metric_name, stats["max"])
        return standard_result(
            source="prometheus",
            severity=severity,
            summary=metric_summary(metric_name, service_name, stats),
            raw=payload,
            service_name=service_name,
            metric_name=metric_name,
            query=promql,
            cluster=cluster,
            namespace=namespace,
            step=step,
            value_count=len(values),
            **stats,
        )

    async def query_service_sli(
        self,
        *,
        service_name: str,
        time_range: dict[str, Any] | None = None,
        cluster: str | None = None,
        namespace: str | None = None,
    ) -> dict[str, Any]:
        error_rate = await self.query_range_metrics(
            service_name=service_name,
            metric_name="error_rate",
            time_range=time_range,
            cluster=cluster,
            namespace=namespace,
        )
        latency = await self.query_range_metrics(
            service_name=service_name,
            metric_name="p95_latency_ms",
            time_range=time_range,
            cluster=cluster,
            namespace=namespace,
        )
        severity = "critical" if error_rate["severity"] == "critical" else latency["severity"]
        return standard_result(
            source="prometheus",
            severity=severity,
            summary=(
                f"{service_name} SLI: error_rate max={error_rate.get('max')}, "
                f"p95_latency_ms max={latency.get('max')}"
            ),
            raw={"error_rate": error_rate, "p95_latency_ms": latency},
            service_name=service_name,
            cluster=cluster or self.config.default_cluster,
            namespace=namespace or self.config.default_namespace,
            error_rate=error_rate,
            p95_latency_ms=latency,
        )

    async def _request_json(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        base_url = self.config.require_base_url("Prometheus")
        async with httpx.AsyncClient(
            base_url=base_url,
            headers=self.config.request_headers(),
            timeout=self.config.timeout_seconds,
        ) as client:
            response = await client.get(path, params={key: value for key, value in params.items() if value is not None})
            response.raise_for_status()
            payload = response.json()
        if payload.get("status") not in (None, "success"):
            raise RuntimeError(f"Prometheus query failed: {payload}")
        return payload


def build_promql(
    metric_name: str,
    *,
    service_name: str,
    cluster: str | None,
    namespace: str | None,
) -> str:
    service_selector = label_selector({"cluster": cluster, "namespace": namespace, "service": service_name})
    return f"{metric_name}{service_selector}"


def extract_values(payload: dict[str, Any]) -> list[float]:
    result = payload.get("data", {}).get("result", [])
    values: list[float] = []
    for item in result:
        if "value" in item:
            value = safe_float(item["value"][1] if isinstance(item["value"], list) and len(item["value"]) > 1 else None)
            if value is not None:
                values.append(value)
        for point in item.get("values", []) or []:
            value = safe_float(point[1] if isinstance(point, list) and len(point) > 1 else None)
            if value is not None:
                values.append(value)
    return values


def metric_severity(metric_name: str, maximum: float | None) -> str:
    if maximum is None:
        return "info"
    if metric_name == "cpu_usage" and maximum >= 90:
        return "critical"
    if metric_name == "cpu_usage" and maximum >= 80:
        return "warning"
    if metric_name == "error_rate" and maximum >= 5:
        return "critical"
    if metric_name == "error_rate" and maximum >= 1:
        return "warning"
    if metric_name == "p95_latency_ms" and maximum >= 1000:
        return "critical"
    if metric_name == "p95_latency_ms" and maximum >= 500:
        return "warning"
    return "info"


def metric_summary(metric_name: str, service_name: str, stats: dict[str, float | None]) -> str:
    return (
        f"{service_name} {metric_name}: latest={stats.get('latest')}, "
        f"max={stats.get('max')}, avg={stats.get('avg')}"
    )
