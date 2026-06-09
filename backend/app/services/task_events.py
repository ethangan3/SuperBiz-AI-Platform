from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models import TaskEvent, TaskLog


async def next_task_event_sequence(db: AsyncSession, *, source: str, task_id: str) -> int:
    result = await db.execute(
        select(func.coalesce(func.max(TaskEvent.sequence), 0)).where(
            TaskEvent.source == source,
            TaskEvent.task_id == task_id,
        )
    )
    return int(result.scalar_one()) + 1


async def write_task_event(
    db: AsyncSession,
    *,
    source: str,
    task_id: str,
    event_type: str,
    title: str,
    level: str = "info",
    message: str | None = None,
    detail: dict[str, Any] | None = None,
) -> TaskEvent:
    event = TaskEvent(
        source=source,
        task_id=task_id,
        sequence=await next_task_event_sequence(db, source=source, task_id=task_id),
        event_type=event_type,
        level=level,
        title=title,
        message=message,
        detail=detail or {},
    )
    db.add(event)
    await db.flush()
    return event


async def write_task_log(
    db: AsyncSession,
    *,
    source: str,
    task_id: str,
    message: str,
    level: str = "info",
    detail: dict[str, Any] | None = None,
) -> TaskLog:
    log = TaskLog(
        source=source,
        task_id=task_id,
        level=level,
        message=message,
        detail=detail or {},
    )
    db.add(log)
    await db.flush()
    return log
