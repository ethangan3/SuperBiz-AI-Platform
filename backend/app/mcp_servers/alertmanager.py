from __future__ import annotations

import os
from typing import Any

from mcp.server.fastmcp import FastMCP

from backend.app.services.observability import AlertmanagerClient, ObservabilityConfig


mcp = FastMCP(
    "superbiz-alertmanager",
    instructions="SuperBiz Alertmanager MCP server for real alert and silence queries.",
)


def client() -> AlertmanagerClient:
    return AlertmanagerClient(ObservabilityConfig.from_env("ALERTMANAGER"))


@mcp.tool(description="Query active and recent Alertmanager alerts.", structured_output=True)
async def query_alerts(
    service_name: str | None = None,
    alert_name: str | None = None,
    time_range: dict[str, Any] | None = None,
    cluster: str | None = None,
    namespace: str | None = None,
    active: bool = True,
) -> dict[str, Any]:
    return await client().query_alerts(
        service_name=service_name,
        alert_name=alert_name,
        time_range=time_range,
        cluster=cluster,
        namespace=namespace,
        active=active,
    )


@mcp.tool(description="Query Alertmanager alert details by fingerprint or labels.", structured_output=True)
async def query_alert_detail(
    fingerprint: str | None = None,
    alert_name: str | None = None,
    service_name: str | None = None,
    cluster: str | None = None,
    namespace: str | None = None,
) -> dict[str, Any]:
    return await client().query_alert_detail(
        fingerprint=fingerprint,
        alert_name=alert_name,
        service_name=service_name,
        cluster=cluster,
        namespace=namespace,
    )


@mcp.tool(description="Query Alertmanager silences.", structured_output=True)
async def query_silences(filter_text: str | None = None) -> dict[str, Any]:
    return await client().query_silences(filter_text=filter_text)


def main() -> None:
    transport = os.getenv("SUPERBIZ_ALERTMANAGER_MCP_TRANSPORT") or os.getenv("SUPERBIZ_MCP_TRANSPORT") or "stdio"
    if transport == "streamable_http":
        transport = "streamable-http"
    mcp.run(transport=transport)  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
