from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from alembic.config import Config
from alembic.script import ScriptDirectory
from redis.asyncio import Redis
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import get_settings
from backend.app.models import MCPServer
from backend.app.schemas.system import DeploymentCheckItem, DeploymentCheckReport


def aggregate_status(items: list[DeploymentCheckItem]) -> str:
    statuses = {item.status for item in items}
    if "danger" in statuses:
        return "danger"
    if "warn" in statuses:
        return "warn"
    return "ok"


def ok(name: str, message: str, detail: dict[str, Any] | None = None) -> DeploymentCheckItem:
    return DeploymentCheckItem(name=name, status="ok", message=message, detail=detail or {})


def warn(
    name: str,
    message: str,
    *,
    remediation: str | None = None,
    detail: dict[str, Any] | None = None,
) -> DeploymentCheckItem:
    return DeploymentCheckItem(name=name, status="warn", message=message, remediation=remediation, detail=detail or {})


def danger(
    name: str,
    message: str,
    *,
    remediation: str | None = None,
    detail: dict[str, Any] | None = None,
) -> DeploymentCheckItem:
    return DeploymentCheckItem(name=name, status="danger", message=message, remediation=remediation, detail=detail or {})


async def build_deployment_check(db: AsyncSession) -> DeploymentCheckReport:
    """Build a non-mutating deployment readiness report."""
    settings = get_settings()
    items = [
        await check_database(db),
        await check_redis(settings.redis_url),
        await check_migrations(db),
        check_storage_dir(settings.storage_dir),
        check_secret_key(settings.secret_key),
        check_default_admin_password(settings.default_admin_password),
        check_llm_key(settings.llm_api_key or settings.dashscope_api_key),
        check_vector_store(settings),
        check_observability(settings),
        await check_mcp_servers(db),
    ]
    return DeploymentCheckReport(
        status=aggregate_status(items),
        checked_at=datetime.now(UTC),
        items=items,
    )


async def check_database(db: AsyncSession) -> DeploymentCheckItem:
    try:
        await db.execute(text("SELECT 1"))
        return ok("database", "PostgreSQL connection is available.")
    except Exception as exc:
        return danger("database", f"PostgreSQL connection failed: {exc}", remediation="Check SUPERBIZ_DATABASE_URL.")


async def check_redis(redis_url: str) -> DeploymentCheckItem:
    client = Redis.from_url(redis_url, socket_connect_timeout=2, socket_timeout=2)
    try:
        await client.ping()
        return ok("redis", "Redis connection is available.")
    except Exception as exc:
        return danger("redis", f"Redis connection failed: {exc}", remediation="Check SUPERBIZ_REDIS_URL.")
    finally:
        await client.aclose()


async def check_migrations(db: AsyncSession) -> DeploymentCheckItem:
    try:
        script = ScriptDirectory.from_config(Config("alembic.ini"))
        expected_head = script.get_current_head()
        result = await db.execute(text("SELECT version_num FROM alembic_version"))
        current = result.scalar_one_or_none()
        if current == expected_head:
            return ok("database_migration", "Database migration is at head.", {"current": current})
        return warn(
            "database_migration",
            "Database migration is not at head.",
            remediation="Run: uv run alembic upgrade head",
            detail={"current": current, "expected": expected_head},
        )
    except Exception as exc:
        return warn(
            "database_migration",
            f"Migration check failed: {exc}",
            remediation="Confirm alembic.ini exists and database is initialized.",
        )


def check_storage_dir(storage_dir: str) -> DeploymentCheckItem:
    path = Path(storage_dir)
    if not path.exists():
        return warn("storage_dir", "Storage directory does not exist yet.", remediation=f"Create directory: {path}")
    if not path.is_dir():
        return danger("storage_dir", "Storage path is not a directory.", remediation=f"Fix storage path: {path}")
    probe = path / ".write_check"
    try:
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return ok("storage_dir", "Storage directory is writable.", {"path": str(path)})
    except Exception as exc:
        return danger("storage_dir", f"Storage directory is not writable: {exc}", remediation=f"Check permissions: {path}")


def check_secret_key(secret_key: str) -> DeploymentCheckItem:
    if secret_key == "change-me-in-env":
        return danger(
            "secret_key",
            "SECRET_KEY is still the default value.",
            remediation="Set SUPERBIZ_SECRET_KEY to a long random value.",
        )
    if len(secret_key) < 24:
        return warn("secret_key", "SECRET_KEY is short.", remediation="Use at least 24 random characters.")
    return ok("secret_key", "SECRET_KEY is customized.")


def check_default_admin_password(password: str) -> DeploymentCheckItem:
    if password == "Admin@123456":
        return danger(
            "default_admin_password",
            "Default admin password is still configured.",
            remediation="Set SUPERBIZ_DEFAULT_ADMIN_PASSWORD and rotate the admin password.",
        )
    return ok("default_admin_password", "Default admin password has been customized.")


def check_llm_key(api_key: str) -> DeploymentCheckItem:
    if not api_key:
        return warn("llm_api_key", "LLM API key is not configured.", remediation="Set SUPERBIZ_LLM_API_KEY.")
    return ok("llm_api_key", "LLM API key is configured.")


def check_vector_store(settings) -> DeploymentCheckItem:
    if settings.vector_store_provider == "local":
        return warn(
            "vector_store",
            "Vector store provider is local.",
            remediation="Use SUPERBIZ_VECTOR_STORE_PROVIDER=milvus for pilot-like deployment.",
        )
    return ok(
        "vector_store",
        "Vector store provider is Milvus.",
        {"host": settings.milvus_host, "port": settings.milvus_port},
    )


def check_observability(settings) -> DeploymentCheckItem:
    missing = [
        name
        for name, value in {
            "PROMETHEUS_URL": settings.prometheus_url,
            "LOKI_URL": settings.loki_url,
            "ALERTMANAGER_URL": settings.alertmanager_url,
        }.items()
        if not value
    ]
    if missing:
        return warn(
            "observability_api",
            f"Missing observability API config: {', '.join(missing)}",
            remediation="Set Prometheus, Loki and Alertmanager URLs in .env.",
        )
    return ok("observability_api", "Observability API URLs are configured.")


async def check_mcp_servers(db: AsyncSession) -> DeploymentCheckItem:
    result = await db.execute(select(MCPServer.status))
    statuses = [status for status in result.scalars().all()]
    if not statuses:
        return warn("mcp_servers", "No MCP servers are registered.", remediation="Run seed or create MCP servers.")
    offline_count = sum(1 for status in statuses if status == "offline")
    unknown_count = sum(1 for status in statuses if status == "unknown")
    if offline_count:
        return danger(
            "mcp_servers",
            f"{offline_count} MCP server(s) are offline.",
            remediation="Open MCP management and run health check.",
            detail={"offline": offline_count, "unknown": unknown_count, "total": len(statuses)},
        )
    if unknown_count:
        return warn(
            "mcp_servers",
            f"{unknown_count} MCP server(s) have unknown status.",
            remediation="Run MCP health checks.",
            detail={"offline": offline_count, "unknown": unknown_count, "total": len(statuses)},
        )
    return ok("mcp_servers", "All MCP servers are online.", {"total": len(statuses)})
