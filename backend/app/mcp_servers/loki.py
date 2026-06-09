from __future__ import annotations

import os
from typing import Any

from mcp.server.fastmcp import FastMCP

from backend.app.services.observability import LokiClient, ObservabilityConfig


mcp = FastMCP(
    "superbiz-loki",
    instructions="SuperBiz Loki MCP server for real log queries.",
)


def client() -> LokiClient:
    return LokiClient(ObservabilityConfig.from_env("LOKI"))


@mcp.tool(description="Query Loki logs by service, keyword and level.", structured_output=True)
async def query_logs(
    service_name: str,
    time_range: dict[str, Any] | None = None,
    keyword: str | None = None,
    level: str | None = None,
    limit: int = 50,
    cluster: str | None = None,
    namespace: str | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    return await client().query_logs(
        service_name=service_name,
        time_range=time_range,
        keyword=keyword,
        level=level,
        limit=limit,
        cluster=cluster,
        namespace=namespace,
        query=query,
    )


@mcp.tool(description="Query Loki error logs for a service.", structured_output=True)
async def query_error_logs(
    service_name: str,
    time_range: dict[str, Any] | None = None,
    limit: int = 50,
    cluster: str | None = None,
    namespace: str | None = None,
) -> dict[str, Any]:
    return await client().query_error_logs(
        service_name=service_name,
        time_range=time_range,
        limit=limit,
        cluster=cluster,
        namespace=namespace,
    )


@mcp.tool(description="Query Loki logs related to a trace id.", structured_output=True)
async def query_trace_related_logs(
    trace_id: str,
    service_name: str | None = None,
    time_range: dict[str, Any] | None = None,
    limit: int = 100,
    cluster: str | None = None,
    namespace: str | None = None,
) -> dict[str, Any]:
    return await client().query_trace_related_logs(
        trace_id=trace_id,
        service_name=service_name,
        time_range=time_range,
        limit=limit,
        cluster=cluster,
        namespace=namespace,
    )


def main() -> None:
    transport = os.getenv("SUPERBIZ_LOKI_MCP_TRANSPORT") or os.getenv("SUPERBIZ_MCP_TRANSPORT") or "stdio"
    if transport == "streamable_http":
        transport = "streamable-http"
    mcp.run(transport=transport)  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
