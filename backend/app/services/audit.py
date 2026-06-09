from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.redaction import redact_sensitive_data
from backend.app.models import AuditLog


async def write_audit_log(
    session: AsyncSession,
    *,
    action: str,
    resource_type: str,
    user_id: str | None = None,
    resource_id: str | None = None,
    detail: dict | None = None,
    ip_address: str | None = None,
) -> None:
    session.add(
        AuditLog(
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            detail=redact_sensitive_data(detail or {}),
            ip_address=ip_address,
        )
    )
