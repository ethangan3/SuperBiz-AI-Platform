from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select

from backend.app.core.deps import DbSession, require_permission
from backend.app.core.exceptions import AppException
from backend.app.models import AIOpsDiagnosisEvent, AIOpsDiagnosisTask, Document, Task, TaskEvent, TaskLog, User
from backend.app.schemas.pagination import PageResponse, build_page_response, normalize_pagination, page_offset
from backend.app.schemas.response import ApiResponse, success_response
from backend.app.schemas.tasks import TaskDetailItem, TaskEventItem, TaskListItem, TaskLogItem, TaskRetryResult
from backend.app.services.task_events import write_task_event
from backend.app.services.task_queue import enqueue_aiops_diagnosis, enqueue_document_index

router = APIRouter(prefix="/tasks", tags=["Tasks"])
CanViewTasks = Annotated[User, Depends(require_permission("tasks:view"))]
STANDARD_TASK_TYPES = ("document_index", "rag_evaluation", "agent_evaluation", "mcp_tool_sync")


def utc_now() -> datetime:
    return datetime.now(UTC)


def to_task_item(task: Task) -> TaskListItem:
    return TaskListItem(
        id=task.id,
        source="task",
        task_type=task.task_type,
        status=task.status,
        progress=task.progress,
        title=task.title,
        payload=task.payload,
        result=task.result,
        error_message=task.error_message,
        worker_job_id=task.worker_job_id,
        created_by=task.created_by,
        created_at=task.created_at,
        queued_at=task.queued_at,
        started_at=task.started_at,
        completed_at=task.completed_at,
        cancel_requested_at=task.cancel_requested_at,
        timeout_seconds=task.timeout_seconds,
    )


def aiops_progress(status: str) -> int:
    if status == "pending":
        return 0
    if status == "running":
        return 50
    return 100


def to_aiops_task_item(task: AIOpsDiagnosisTask) -> TaskListItem:
    return TaskListItem(
        id=task.id,
        source="aiops",
        task_type="aiops_diagnosis",
        status=task.status,
        progress=task.progress if task.progress is not None else aiops_progress(task.status),
        title=f"AIOps 诊断: {task.service_name} / {task.alert_name}",
        payload={
            "incident_id": task.incident_id,
            "cluster": task.cluster,
            "namespace": task.namespace,
            "service_name": task.service_name,
            "alert_name": task.alert_name,
            "time_range": task.time_range,
            "problem_description": task.problem_description,
        },
        result={
            "evidence_count": len(task.evidence),
            "has_report": bool(task.report),
        }
        if task.status == "success"
        else None,
        error_message=task.error_message or (task.report if task.status == "failed" else None),
        worker_job_id=task.worker_job_id,
        created_by=task.created_by,
        created_at=task.created_at,
        queued_at=task.queued_at,
        started_at=task.started_at,
        completed_at=task.completed_at,
        cancel_requested_at=task.cancel_requested_at,
        timeout_seconds=task.timeout_seconds,
    )


def task_event_to_item(event: TaskEvent) -> TaskEventItem:
    return TaskEventItem(
        id=event.id,
        source=event.source,
        task_id=event.task_id,
        sequence=event.sequence,
        event_type=event.event_type,
        level=event.level,
        title=event.title,
        message=event.message,
        detail=event.detail,
        created_at=event.created_at,
    )


def aiops_event_to_task_event_item(event: AIOpsDiagnosisEvent) -> TaskEventItem:
    return TaskEventItem(
        id=event.id,
        source="aiops",
        task_id=event.task_id,
        sequence=event.sequence,
        event_type=event.event_type,
        level="info",
        title=event.title,
        message=None,
        detail=event.detail,
        created_at=event.created_at,
    )


def task_log_to_item(log: TaskLog) -> TaskLogItem:
    return TaskLogItem(
        id=log.id,
        source=log.source,
        task_id=log.task_id,
        level=log.level,
        message=log.message,
        detail=log.detail,
        created_at=log.created_at,
    )


async def get_task_item_or_404(db: DbSession, source: str, task_id: str) -> TaskListItem:
    if source == "task":
        task = await db.get(Task, task_id)
        if task is None:
            raise AppException("任务不存在", code=404801, status_code=404)
        return to_task_item(task)
    if source == "aiops":
        task = await db.get(AIOpsDiagnosisTask, task_id)
        if task is None:
            raise AppException("任务不存在", code=404801, status_code=404)
        return to_aiops_task_item(task)
    if source == "mcp":
        task = await db.get(Task, task_id)
        if task is None or task.task_type != "mcp_tool_sync":
            raise AppException("任务不存在", code=404801, status_code=404)
        item = to_task_item(task)
        item.source = "mcp"
        return item
    raise AppException("不支持的任务来源", code=400803, status_code=400)


async def list_task_events(db: DbSession, *, source: str, task_id: str) -> list[TaskEventItem]:
    result = await db.execute(
        select(TaskEvent)
        .where(TaskEvent.source == source, TaskEvent.task_id == task_id)
        .order_by(TaskEvent.sequence.asc(), TaskEvent.created_at.asc())
    )
    events = [task_event_to_item(event) for event in result.scalars().all()]
    if source == "aiops":
        aiops_result = await db.execute(
            select(AIOpsDiagnosisEvent)
            .where(AIOpsDiagnosisEvent.task_id == task_id)
            .order_by(AIOpsDiagnosisEvent.sequence.asc())
        )
        events.extend(aiops_event_to_task_event_item(event) for event in aiops_result.scalars().all())
        events.sort(key=lambda event: (event.created_at, event.sequence))
    return events


async def list_task_logs(db: DbSession, *, source: str, task_id: str) -> list[TaskLogItem]:
    result = await db.execute(
        select(TaskLog)
        .where(TaskLog.source == source, TaskLog.task_id == task_id)
        .order_by(TaskLog.created_at.asc())
    )
    return [task_log_to_item(log) for log in result.scalars().all()]


def should_include_standard_tasks(source: str | None, task_type: str | None) -> bool:
    return source in (None, "task", "mcp") and task_type in (None, *STANDARD_TASK_TYPES)


def should_include_aiops_tasks(source: str | None, task_type: str | None) -> bool:
    return source in (None, "aiops") and task_type in (None, "aiops_diagnosis")


def apply_standard_task_filters(statement, *, source: str | None, task_type: str | None, status: str | None):
    if task_type:
        statement = statement.where(Task.task_type == task_type)
    elif source == "mcp":
        statement = statement.where(Task.task_type == "mcp_tool_sync")
    else:
        statement = statement.where(Task.task_type.in_(STANDARD_TASK_TYPES))
    if status:
        statement = statement.where(Task.status == status)
    return statement


async def count_standard_tasks(db: DbSession, *, source: str | None, task_type: str | None, status: str | None) -> int:
    statement = apply_standard_task_filters(select(func.count(Task.id)), source=source, task_type=task_type, status=status)
    result = await db.execute(statement)
    return int(result.scalar_one())


async def fetch_standard_tasks(
    db: DbSession,
    *,
    source: str | None,
    task_type: str | None,
    status: str | None,
    limit: int,
) -> list[TaskListItem]:
    statement = apply_standard_task_filters(
        select(Task).order_by(Task.created_at.desc()),
        source=source,
        task_type=task_type,
        status=status,
    ).limit(limit)
    result = await db.execute(statement)
    items: list[TaskListItem] = []
    for task in result.scalars().all():
        item = to_task_item(task)
        if task.task_type == "mcp_tool_sync":
            item.source = "mcp"
        items.append(item)
    return items


async def count_aiops_tasks(db: DbSession, *, status: str | None) -> int:
    statement = select(func.count(AIOpsDiagnosisTask.id))
    if status:
        statement = statement.where(AIOpsDiagnosisTask.status == status)
    result = await db.execute(statement)
    return int(result.scalar_one())


async def fetch_aiops_tasks(db: DbSession, *, status: str | None, limit: int) -> list[TaskListItem]:
    statement = select(AIOpsDiagnosisTask).order_by(AIOpsDiagnosisTask.created_at.desc()).limit(limit)
    if status:
        statement = statement.where(AIOpsDiagnosisTask.status == status)
    result = await db.execute(statement)
    return [to_aiops_task_item(task) for task in result.scalars().all()]


@router.get("", response_model=ApiResponse[list[TaskListItem] | PageResponse[TaskListItem]])
async def list_tasks(
    request: Request,
    db: DbSession,
    _: CanViewTasks,
    task_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
    source: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    paged: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict:
    items: list[TaskListItem] = []

    include_standard_tasks = should_include_standard_tasks(source, task_type)
    include_aiops_tasks = should_include_aiops_tasks(source, task_type)

    if paged:
        normalized_page, normalized_size = normalize_pagination(page, page_size)
        fetch_limit = page_offset(normalized_page, normalized_size) + normalized_size
        total = 0

        if include_standard_tasks:
            total += await count_standard_tasks(db, source=source, task_type=task_type, status=status)
            items.extend(
                await fetch_standard_tasks(
                    db,
                    source=source,
                    task_type=task_type,
                    status=status,
                    limit=fetch_limit,
                )
            )

        if include_aiops_tasks:
            total += await count_aiops_tasks(db, status=status)
            items.extend(await fetch_aiops_tasks(db, status=status, limit=fetch_limit))

        items.sort(key=lambda item: item.created_at, reverse=True)
        start = page_offset(normalized_page, normalized_size)
        page_items = [item.model_dump() for item in items[start : start + normalized_size]]
        data = build_page_response(
            page_items,
            total=total,
            page=normalized_page,
            page_size=normalized_size,
        )
        return success_response(data.model_dump(), request_id=getattr(request.state, "request_id", None))

    if include_standard_tasks:
        items.extend(await fetch_standard_tasks(db, source=source, task_type=task_type, status=status, limit=limit))

    if include_aiops_tasks:
        items.extend(await fetch_aiops_tasks(db, status=status, limit=limit))

    items.sort(key=lambda item: item.created_at, reverse=True)
    tasks = [item.model_dump() for item in items[:limit]]
    return success_response(tasks, request_id=getattr(request.state, "request_id", None))


@router.get("/{source}/{task_id}", response_model=ApiResponse[TaskDetailItem])
async def get_task_detail(source: str, task_id: str, request: Request, db: DbSession, _: CanViewTasks) -> dict:
    base = await get_task_item_or_404(db, source, task_id)
    events = await list_task_events(db, source=source, task_id=task_id)
    logs = await list_task_logs(db, source=source, task_id=task_id)
    detail = TaskDetailItem(**base.model_dump(), events=events, logs=logs)
    return success_response(detail.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.get("/{source}/{task_id}/events", response_model=ApiResponse[list[TaskEventItem]])
async def get_task_events(source: str, task_id: str, request: Request, db: DbSession, _: CanViewTasks) -> dict:
    await get_task_item_or_404(db, source, task_id)
    events = await list_task_events(db, source=source, task_id=task_id)
    return success_response([event.model_dump() for event in events], request_id=getattr(request.state, "request_id", None))


@router.get("/{source}/{task_id}/logs", response_model=ApiResponse[list[TaskLogItem]])
async def get_task_logs(source: str, task_id: str, request: Request, db: DbSession, _: CanViewTasks) -> dict:
    await get_task_item_or_404(db, source, task_id)
    logs = await list_task_logs(db, source=source, task_id=task_id)
    return success_response([log.model_dump() for log in logs], request_id=getattr(request.state, "request_id", None))


@router.post("/{source}/{task_id}/retry", response_model=ApiResponse[TaskRetryResult])
async def retry_task(
    source: str,
    task_id: str,
    request: Request,
    db: DbSession,
    current_user: CanViewTasks,
) -> dict:
    if source == "task":
        task = await db.get(Task, task_id)
        if task is None:
            raise AppException("任务不存在", code=404801, status_code=404)
        if task.task_type != "document_index":
            raise AppException("当前任务类型暂不支持重试", code=400801, status_code=400)
        document_id = task.payload.get("document_id")
        if not isinstance(document_id, str):
            raise AppException("任务缺少 document_id，无法重试", code=400802, status_code=400)
        document = await db.get(Document, document_id)
        if document is None:
            raise AppException("关联文档不存在，无法重试", code=404802, status_code=404)

        task.status = "pending"
        task.progress = 0
        task.error_message = None
        task.result = None
        task.worker_job_id = None
        task.queued_at = utc_now()
        task.started_at = None
        task.completed_at = None
        task.cancel_requested_at = None
        document.parse_status = "uploaded"
        document.index_status = "pending"
        await db.flush()
        job_id = await enqueue_document_index(document.id, task.id)
        task.status = "queued"
        task.worker_job_id = job_id
        await write_task_event(
            db,
            source="task",
            task_id=task.id,
            event_type="queued",
            title="文档索引任务已重新入队",
            detail={"worker_job_id": job_id},
        )
        await db.commit()
        data = TaskRetryResult(id=task.id, source=source, status=task.status, message="任务已重新提交")
        return success_response(data.model_dump(), request_id=getattr(request.state, "request_id", None))

    if source == "aiops":
        task = await db.get(AIOpsDiagnosisTask, task_id)
        if task is None:
            raise AppException("任务不存在", code=404801, status_code=404)
        task.status = "queued"
        task.progress = 0
        task.error_message = None
        task.report = None
        task.evidence = []
        task.worker_job_id = None
        task.queued_at = utc_now()
        task.started_at = None
        task.completed_at = None
        task.cancel_requested_at = None
        await db.flush()
        job_id = await enqueue_aiops_diagnosis(task.id, current_user.id)
        task.worker_job_id = job_id
        await write_task_event(
            db,
            source="aiops",
            task_id=task.id,
            event_type="queued",
            title="AIOps 诊断任务已重新入队",
            detail={"worker_job_id": job_id},
        )
        await db.commit()
        data = TaskRetryResult(id=task.id, source=source, status=task.status, message="诊断任务已重新提交")
        return success_response(data.model_dump(), request_id=getattr(request.state, "request_id", None))

    raise AppException("不支持的任务来源", code=400803, status_code=400)


@router.post("/{source}/{task_id}/cancel", response_model=ApiResponse[TaskRetryResult])
async def cancel_task(source: str, task_id: str, request: Request, db: DbSession, _: CanViewTasks) -> dict:
    if source == "task":
        task = await db.get(Task, task_id)
        if task is None:
            raise AppException("任务不存在", code=404801, status_code=404)
        task.cancel_requested_at = utc_now()
        if task.status in {"pending", "queued"}:
            task.status = "canceled"
            task.progress = 100
            task.completed_at = utc_now()
        await write_task_event(
            db,
            source="task",
            task_id=task.id,
            event_type="cancel_requested",
            level="warn",
            title="已请求取消任务",
        )
        await db.commit()
        data = TaskRetryResult(id=task.id, source=source, status=task.status, message="已请求取消任务")
        return success_response(data.model_dump(), request_id=getattr(request.state, "request_id", None))

    if source == "mcp":
        task = await db.get(Task, task_id)
        if task is None or task.task_type != "mcp_tool_sync":
            raise AppException("任务不存在", code=404801, status_code=404)
        task.cancel_requested_at = utc_now()
        if task.status in {"pending", "queued"}:
            task.status = "canceled"
            task.progress = 100
            task.completed_at = utc_now()
        await write_task_event(
            db,
            source="mcp",
            task_id=task.id,
            event_type="cancel_requested",
            level="warn",
            title="已请求取消 MCP 同步任务",
        )
        await db.commit()
        data = TaskRetryResult(id=task.id, source=source, status=task.status, message="已请求取消任务")
        return success_response(data.model_dump(), request_id=getattr(request.state, "request_id", None))

    if source == "aiops":
        task = await db.get(AIOpsDiagnosisTask, task_id)
        if task is None:
            raise AppException("任务不存在", code=404801, status_code=404)
        task.cancel_requested_at = utc_now()
        if task.status in {"pending", "queued"}:
            task.status = "canceled"
            task.progress = 100
            task.completed_at = utc_now()
        await write_task_event(
            db,
            source="aiops",
            task_id=task.id,
            event_type="cancel_requested",
            level="warn",
            title="已请求取消 AIOps 诊断任务",
        )
        await db.commit()
        data = TaskRetryResult(id=task.id, source=source, status=task.status, message="已请求取消任务")
        return success_response(data.model_dump(), request_id=getattr(request.state, "request_id", None))

    raise AppException("不支持的任务来源", code=400803, status_code=400)
