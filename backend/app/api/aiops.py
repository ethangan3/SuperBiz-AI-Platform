from typing import Annotated
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select

from backend.app.core.deps import DbSession, require_permission
from backend.app.core.exceptions import AppException
from backend.app.models import AIOpsDiagnosisEvent, AIOpsDiagnosisTask, User
from backend.app.schemas.aiops import (
    AIOpsDiagnosisCreateRequest,
    AIOpsDiagnosisDetail,
    AIOpsDiagnosisEventItem,
    AIOpsDiagnosisItem,
    AIOpsRunRequest,
)
from backend.app.schemas.response import ApiResponse, success_response
from backend.app.services.audit import write_audit_log
from backend.app.services.task_events import write_task_event
from backend.app.services.task_queue import enqueue_aiops_diagnosis


router = APIRouter(prefix="/aiops", tags=["AIOps"])
CanUseAIOps = Annotated[User, Depends(require_permission("aiops:use"))]


def utc_now() -> datetime:
    return datetime.now(UTC)


async def get_task_or_404(db: DbSession, task_id: str) -> AIOpsDiagnosisTask:
    result = await db.execute(select(AIOpsDiagnosisTask).where(AIOpsDiagnosisTask.id == task_id))
    task = result.scalar_one_or_none()
    if task is None:
        raise AppException("诊断任务不存在", code=404701, status_code=404)
    return task


async def get_events(db: DbSession, task_id: str) -> list[AIOpsDiagnosisEvent]:
    result = await db.execute(
        select(AIOpsDiagnosisEvent)
        .where(AIOpsDiagnosisEvent.task_id == task_id)
        .order_by(AIOpsDiagnosisEvent.sequence.asc())
    )
    return list(result.scalars().all())


def task_to_item(task: AIOpsDiagnosisTask) -> AIOpsDiagnosisItem:
    return AIOpsDiagnosisItem(
        id=task.id,
        incident_id=task.incident_id,
        cluster=task.cluster,
        namespace=task.namespace,
        service_name=task.service_name,
        alert_name=task.alert_name,
        time_range=task.time_range,
        problem_description=task.problem_description,
        status=task.status,
        progress=task.progress,
        report=task.report,
        evidence=task.evidence,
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


def event_to_item(event: AIOpsDiagnosisEvent) -> AIOpsDiagnosisEventItem:
    return AIOpsDiagnosisEventItem(
        id=event.id,
        task_id=event.task_id,
        sequence=event.sequence,
        event_type=event.event_type,
        title=event.title,
        detail=event.detail,
        created_at=event.created_at,
    )


async def task_to_detail(db: DbSession, task: AIOpsDiagnosisTask) -> AIOpsDiagnosisDetail:
    base = task_to_item(task)
    events = await get_events(db, task.id)
    return AIOpsDiagnosisDetail(
        **base.model_dump(),
        events=[event_to_item(event) for event in events],
    )


@router.get("/diagnoses", response_model=ApiResponse[list[AIOpsDiagnosisItem]])
async def list_diagnoses(
    request: Request,
    db: DbSession,
    _: CanUseAIOps,
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> dict:
    statement = select(AIOpsDiagnosisTask).order_by(AIOpsDiagnosisTask.created_at.desc()).limit(limit)
    if status:
        statement = statement.where(AIOpsDiagnosisTask.status == status)
    result = await db.execute(statement)
    items = [task_to_item(task).model_dump() for task in result.scalars().all()]
    return success_response(items, request_id=getattr(request.state, "request_id", None))


@router.post("/diagnoses", response_model=ApiResponse[AIOpsDiagnosisDetail])
async def create_diagnosis(
    payload: AIOpsDiagnosisCreateRequest,
    request: Request,
    db: DbSession,
    current_user: CanUseAIOps,
) -> dict:
    task = AIOpsDiagnosisTask(
        cluster=payload.cluster,
        namespace=payload.namespace,
        service_name=payload.service_name,
        alert_name=payload.alert_name,
        time_range=payload.time_range,
        problem_description=payload.problem_description,
        created_by=current_user.id,
    )
    db.add(task)
    await write_audit_log(
        db,
        action="aiops.diagnosis.create",
        resource_type="aiops_diagnosis",
        resource_id=task.id,
        user_id=current_user.id,
        detail=payload.model_dump(),
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    detail = await task_to_detail(db, task)
    return success_response(detail.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.get("/diagnoses/{task_id}", response_model=ApiResponse[AIOpsDiagnosisDetail])
async def get_diagnosis(task_id: str, request: Request, db: DbSession, _: CanUseAIOps) -> dict:
    task = await get_task_or_404(db, task_id)
    detail = await task_to_detail(db, task)
    return success_response(detail.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.post("/diagnoses/{task_id}/run", response_model=ApiResponse[AIOpsDiagnosisDetail])
async def run_diagnosis(
    task_id: str,
    _payload: AIOpsRunRequest,
    request: Request,
    db: DbSession,
    current_user: CanUseAIOps,
) -> dict:
    task = await get_task_or_404(db, task_id)
    if task.status == "running":
        raise AppException("诊断任务正在运行", code=400701, status_code=400)
    task.status = "queued"
    task.progress = 0
    task.error_message = None
    task.report = None
    task.evidence = []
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
        title="AIOps 诊断任务已入队",
        detail={"worker_job_id": job_id},
    )
    await db.commit()
    detail = await task_to_detail(db, task)
    return success_response(detail.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.get("/diagnoses/{task_id}/events", response_model=ApiResponse[list[AIOpsDiagnosisEventItem]])
async def list_diagnosis_events(task_id: str, request: Request, db: DbSession, _: CanUseAIOps) -> dict:
    await get_task_or_404(db, task_id)
    events = await get_events(db, task_id)
    return success_response(
        [event_to_item(event).model_dump() for event in events],
        request_id=getattr(request.state, "request_id", None),
    )
