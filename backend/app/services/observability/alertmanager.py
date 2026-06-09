from __future__ import annotations

from typing import Any

import httpx

from backend.app.services.observability.common import (
    ObservabilityConfig,
    normalize_scope,
    standard_result,
)


class AlertmanagerClient:
    def __init__(self, config: ObservabilityConfig) -> None:
        self.config = config

    async def query_alerts(
        self,
        *,
        service_name: str | None = None,
        alert_name: str | None = None,
        time_range: dict[str, Any] | None = None,
        cluster: str | None = None,
        namespace: str | None = None,
        active: bool = True,
    ) -> dict[str, Any]:
        cluster, namespace = normalize_scope(cluster=cluster, namespace=namespace, config=self.config)
        payload = await self._request_json(
            "/api/v2/alerts",
            build_alert_params(
                service_name=service_name,
                alert_name=alert_name,
                cluster=cluster,
                namespace=namespace,
                active=active,
            ),
        )
        severity = alert_severity(payload)
        return standard_result(
            source="alertmanager",
            severity=severity,
            summary=f"matched {len(payload)} alerts",
            raw=payload,
            service_name=service_name,
            alert_name=alert_name,
            time_range=time_range,
            cluster=cluster,
            namespace=namespace,
            count=len(payload),
            alerts=payload,
        )

    async def query_alert_detail(
        self,
        *,
        fingerprint: str | None = None,
        alert_name: str | None = None,
        service_name: str | None = None,
        cluster: str | None = None,
        namespace: str | None = None,
    ) -> dict[str, Any]:
        alerts = await self.query_alerts(
            service_name=service_name,
            alert_name=alert_name,
            cluster=cluster,
            namespace=namespace,
        )
        matched = alerts["alerts"]
        if fingerprint:
            matched = [item for item in matched if item.get("fingerprint") == fingerprint]
        return standard_result(
            source="alertmanager",
            severity=alert_severity(matched),
            summary=f"matched {len(matched)} alert details",
            raw=matched,
            fingerprint=fingerprint,
            alert_name=alert_name,
            service_name=service_name,
            cluster=cluster or self.config.default_cluster,
            namespace=namespace or self.config.default_namespace,
            count=len(matched),
            alerts=matched,
        )

    async def query_silences(self, *, filter_text: str | None = None) -> dict[str, Any]:
        params = {"filter": filter_text} if filter_text else {}
        payload = await self._request_json("/api/v2/silences", params)
        return standard_result(
            source="alertmanager",
            severity="info",
            summary=f"matched {len(payload)} silences",
            raw=payload,
            count=len(payload),
            silences=payload,
        )

    async def _request_json(self, path: str, params: dict[str, Any] | list[tuple[str, str]]) -> Any:
        base_url = self.config.require_base_url("Alertmanager")
        async with httpx.AsyncClient(
            base_url=base_url,
            headers=self.config.request_headers(),
            timeout=self.config.timeout_seconds,
        ) as client:
            response = await client.get(path, params=params)
            response.raise_for_status()
            return response.json()


def build_alert_params(
    *,
    service_name: str | None,
    alert_name: str | None,
    cluster: str | None,
    namespace: str | None,
    active: bool,
) -> list[tuple[str, str]]:
    filters: list[str] = []
    if alert_name:
        filters.append(f"alertname={alert_name}")
    if service_name:
        filters.append(f"service={service_name}")
    if cluster:
        filters.append(f"cluster={cluster}")
    if namespace:
        filters.append(f"namespace={namespace}")
    params = [("filter", item) for item in filters]
    params.append(("active", str(active).lower()))
    params.append(("silenced", "false"))
    params.append(("inhibited", "false"))
    return params


def alert_severity(alerts: list[dict[str, Any]]) -> str:
    severities = {
        str(item.get("labels", {}).get("severity", "")).lower()
        for item in alerts
        if isinstance(item, dict)
    }
    if severities & {"critical", "fatal", "page"}:
        return "critical"
    if severities & {"warning", "warn"}:
        return "warning"
    return "info"
