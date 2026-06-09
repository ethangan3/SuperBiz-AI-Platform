from __future__ import annotations

import os
from typing import Any

from mcp.server.fastmcp import FastMCP

from backend.app.services.observability import ObservabilityConfig, PrometheusClient


mcp = FastMCP(
    "superbiz-prometheus",
    instructions="SuperBiz Prometheus MCP server for real metrics and SLI queries.",
)


def client() -> PrometheusClient:
    return PrometheusClient(ObservabilityConfig.from_env("PROMETHEUS"))


@mcp.tool(description="Query an instant Prometheus metric for a service.", structured_output=True)
async def query_metrics(
    service_name: str,
    metric_name: str,
    time_range: dict[str, Any] | None = None,
    cluster: str | None = None,
    namespace: str | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    return await client().query_metrics(
        service_name=service_name,
        metric_name=metric_name,
        time_range=time_range,
        cluster=cluster,
        namespace=namespace,
        query=query,
    )


@mcp.tool(description="Query a Prometheus range metric for a service.", structured_output=True)
async def query_range_metrics(
    service_name: str,
    metric_name: str,
    time_range: dict[str, Any] | None = None,
    cluster: str | None = None,
    namespace: str | None = None,
    query: str | None = None,
    step: str = "60s",
) -> dict[str, Any]:
    return await client().query_range_metrics(
        service_name=service_name,
        metric_name=metric_name,
        time_range=time_range,
        cluster=cluster,
        namespace=namespace,
        query=query,
        step=step,
    )


@mcp.tool(description="Query basic service SLI signals from Prometheus.", structured_output=True)
async def query_service_sli(
    service_name: str,
    time_range: dict[str, Any] | None = None,
    cluster: str | None = None,
    namespace: str | None = None,
) -> dict[str, Any]:
    return await client().query_service_sli(
        service_name=service_name,
        time_range=time_range,
        cluster=cluster,
        namespace=namespace,
    )


def main() -> None:
    transport = os.getenv("SUPERBIZ_PROMETHEUS_MCP_TRANSPORT") or os.getenv("SUPERBIZ_MCP_TRANSPORT") or "stdio"
    if transport == "streamable_http":
        transport = "streamable-http"
    mcp.run(transport=transport)  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
