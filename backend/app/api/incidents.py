from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, select

from backend.app.core.deps import DbSession, require_permission
from backend.app.core.exceptions import AppException
from backend.app.models import Incident, IncidentComment, IncidentEvent, IncidentEvidence, User
from backend.app.schemas.incidents import (
    IncidentCommentCreateRequest,
    IncidentCommentItem,
    IncidentCreateRequest,
    IncidentDetail,
    IncidentDiagnoseResult,
    IncidentEventItem,
    IncidentEvidenceItem,
    IncidentItem,
    IncidentResolveRequest,
    IncidentUpdateRequest,
)
from backend.app.schemas.pagination import PageResponse, build_page_response, normalize_pagination, page_offset
from backend.app.schemas.response import ApiResponse, success_response
from backend.app.services.aiops_workflow import (
    build_incident_report_markdown,
    count_incident_children,
    create_incident_diagnosis,
    list_incident_comments,
    list_incident_evidence,
    list_incident_events,
    write_incident_event,
)
from backend.app.services.audit import write_audit_log


router = APIRouter(prefix="/incidents", tags=["Incidents"])
CanViewIncidents = Annotated[User, Depends(require_permission("incidents:view"))]
CanManageIncidents = Annotated[User, Depends(require_permission("incidents:manage"))]
CanDiagnoseIncidents = Annotated[User, Depends(require_permission("incidents:diagnose"))]
CanCommentIncidents = Annotated[User, Depends(require_permission("incidents:comment"))]
ARCHIVED_INCIDENT_STATUSES = {"resolved", "closed"}


def utc_now() -> datetime:
    return datetime.now(UTC)


async def get_incident_or_404(db: DbSession, incident_id: str) -> Incident:
    incident = await db.get(Incident, incident_id)
    if incident is None:
        raise AppException("Incident 不存在", code=404901, status_code=404)
    return incident


async def incident_to_item(db: DbSession, incident: Incident) -> IncidentItem:
    event_count, evidence_count, comment_count = await count_incident_children(db, incident.id)
    return IncidentItem(
        id=incident.id,
        title=incident.title,
        severity=incident.severity,
        status=incident.status,
        cluster=incident.cluster,
        namespace=incident.namespace,
        service_name=incident.service_name,
        alert_name=incident.alert_name,
        time_range=incident.time_range,
        description=incident.description,
        labels=incident.labels,
        source=incident.source,
        current_diagnosis_task_id=incident.current_diagnosis_task_id,
        root_cause=incident.root_cause,
        impact_summary=incident.impact_summary,
        resolution_summary=incident.resolution_summary,
        created_by=incident.created_by,
        assignee_id=incident.assignee_id,
        created_at=incident.created_at,
        updated_at=incident.updated_at,
        resolved_at=incident.resolved_at,
        closed_at=incident.closed_at,
        event_count=event_count,
        evidence_count=evidence_count,
        comment_count=comment_count,
    )


def event_to_item(event: IncidentEvent) -> IncidentEventItem:
    return IncidentEventItem(
        id=event.id,
        incident_id=event.incident_id,
        event_type=event.event_type,
        title=event.title,
        detail=event.detail,
        created_by=event.created_by,
        created_at=event.created_at,
    )


def evidence_to_item(evidence: IncidentEvidence) -> IncidentEvidenceItem:
    return IncidentEvidenceItem(
        id=evidence.id,
        incident_id=evidence.incident_id,
        diagnosis_task_id=evidence.diagnosis_task_id,
        source=evidence.source,
        title=evidence.title,
        summary=evidence.summary,
        severity=evidence.severity,
        confidence=evidence.confidence,
        payload=evidence.payload,
        created_at=evidence.created_at,
    )


def comment_to_item(comment: IncidentComment) -> IncidentCommentItem:
    return IncidentCommentItem(
        id=comment.id,
        incident_id=comment.incident_id,
        body=comment.body,
        created_by=comment.created_by,
        created_at=comment.created_at,
    )


async def incident_to_detail(db: DbSession, incident: Incident) -> IncidentDetail:
    base = await incident_to_item(db, incident)
    events = await list_incident_events(db, incident.id)
    evidence = await list_incident_evidence(db, incident.id)
    comments = await list_incident_comments(db, incident.id)
    return IncidentDetail(
        **base.model_dump(),
        events=[event_to_item(event) for event in events],
        evidence=[evidence_to_item(item) for item in evidence],
        comments=[comment_to_item(comment) for comment in comments],
    )


def apply_incident_filters(statement, *, status: str | None, severity: str | None, service_name: str | None, alert_name: str | None):
    if status:
        statement = statement.where(Incident.status == status)
    if severity:
        statement = statement.where(Incident.severity == severity)
    if service_name:
        statement = statement.where(Incident.service_name.ilike(f"%{service_name}%"))
    if alert_name:
        statement = statement.where(Incident.alert_name.ilike(f"%{alert_name}%"))
    return statement


@router.get("", response_model=ApiResponse[list[IncidentItem] | PageResponse[IncidentItem]])
async def list_incidents(
    request: Request,
    db: DbSession,
    _: CanViewIncidents,
    status: str | None = Query(default=None),
    severity: str | None = Query(default=None),
    service_name: str | None = Query(default=None),
    alert_name: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    paged: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> dict:
    if paged:
        normalized_page, normalized_size = normalize_pagination(page, page_size)
        count_statement = apply_incident_filters(
            select(func.count(Incident.id)),
            status=status,
            severity=severity,
            service_name=service_name,
            alert_name=alert_name,
        )
        total_result = await db.execute(count_statement)
        total = int(total_result.scalar_one())
        statement = apply_incident_filters(
            select(Incident).order_by(Incident.created_at.desc()),
            status=status,
            severity=severity,
            service_name=service_name,
            alert_name=alert_name,
        ).offset(page_offset(normalized_page, normalized_size)).limit(normalized_size)
        result = await db.execute(statement)
        items = [await incident_to_item(db, incident) for incident in result.scalars().all()]
        data = build_page_response(
            [item.model_dump() for item in items],
            total=total,
            page=normalized_page,
            page_size=normalized_size,
        )
        return success_response(data.model_dump(), request_id=getattr(request.state, "request_id", None))

    statement = apply_incident_filters(
        select(Incident).order_by(Incident.created_at.desc()).limit(limit),
        status=status,
        severity=severity,
        service_name=service_name,
        alert_name=alert_name,
    )
    result = await db.execute(statement)
    items = [await incident_to_item(db, incident) for incident in result.scalars().all()]
    return success_response([item.model_dump() for item in items], request_id=getattr(request.state, "request_id", None))


@router.post("", response_model=ApiResponse[IncidentDetail])
async def create_incident(
    payload: IncidentCreateRequest,
    request: Request,
    db: DbSession,
    current_user: CanManageIncidents,
) -> dict:
    title = payload.title or f"{payload.service_name} / {payload.alert_name}"
    incident = Incident(
        title=title,
        severity=payload.severity,
        status="open",
        cluster=payload.cluster,
        namespace=payload.namespace,
        service_name=payload.service_name,
        alert_name=payload.alert_name,
        time_range=payload.time_range,
        description=payload.description,
        labels=payload.labels,
        source=payload.source,
        created_by=current_user.id,
        assignee_id=payload.assignee_id,
    )
    db.add(incident)
    await db.flush()
    await write_incident_event(
        db,
        incident_id=incident.id,
        event_type="created",
        title="Incident 已创建",
        detail=payload.model_dump(),
        created_by=current_user.id,
    )
    await write_audit_log(
        db,
        action="incidents.create",
        resource_type="incident",
        resource_id=incident.id,
        user_id=current_user.id,
        detail=payload.model_dump(),
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    detail = await incident_to_detail(db, incident)
    return success_response(detail.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.get("/{incident_id}", response_model=ApiResponse[IncidentDetail])
async def get_incident(incident_id: str, request: Request, db: DbSession, _: CanViewIncidents) -> dict:
    incident = await get_incident_or_404(db, incident_id)
    detail = await incident_to_detail(db, incident)
    return success_response(detail.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.patch("/{incident_id}", response_model=ApiResponse[IncidentDetail])
async def update_incident(
    incident_id: str,
    payload: IncidentUpdateRequest,
    request: Request,
    db: DbSession,
    current_user: CanManageIncidents,
) -> dict:
    incident = await get_incident_or_404(db, incident_id)
    update_data = payload.model_dump(exclude_unset=True)
    requested_status = update_data.get("status")
    if (
        requested_status is not None
        and incident.status in ARCHIVED_INCIDENT_STATUSES
        and requested_status != incident.status
    ):
        raise AppException("已归档的 Incident 不能再变更状态", code=400904, status_code=400)
    for field, value in update_data.items():
        if field in {"title", "severity", "status", "service_name", "alert_name"} and value is None:
            raise AppException(f"{field} 不能为空", code=400901, status_code=400)
        setattr(incident, field, value)
    if payload.status == "resolved" and incident.resolved_at is None:
        incident.resolved_at = utc_now()
    if payload.status == "closed" and incident.closed_at is None:
        incident.closed_at = utc_now()
    await write_incident_event(
        db,
        incident_id=incident.id,
        event_type="updated",
        title="Incident 已更新",
        detail=update_data,
        created_by=current_user.id,
    )
    await write_audit_log(
        db,
        action="incidents.update",
        resource_type="incident",
        resource_id=incident.id,
        user_id=current_user.id,
        detail=update_data,
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    detail = await incident_to_detail(db, incident)
    return success_response(detail.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.post("/{incident_id}/diagnose", response_model=ApiResponse[IncidentDiagnoseResult])
async def diagnose_incident(
    incident_id: str,
    request: Request,
    db: DbSession,
    current_user: CanDiagnoseIncidents,
) -> dict:
    incident = await get_incident_or_404(db, incident_id)
    if incident.status in ARCHIVED_INCIDENT_STATUSES:
        raise AppException("已解决或已关闭的 Incident 不能再次运行诊断", code=400902, status_code=400)
    task = await create_incident_diagnosis(db, incident=incident, user_id=current_user.id)
    await write_audit_log(
        db,
        action="incidents.diagnose",
        resource_type="incident",
        resource_id=incident.id,
        user_id=current_user.id,
        detail={"task_id": task.id},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    data = IncidentDiagnoseResult(
        incident_id=incident.id,
        task_id=task.id,
        status=task.status,
        message="Incident 诊断任务已入队",
    )
    return success_response(data.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.get("/{incident_id}/events", response_model=ApiResponse[list[IncidentEventItem]])
async def get_incident_events(incident_id: str, request: Request, db: DbSession, _: CanViewIncidents) -> dict:
    await get_incident_or_404(db, incident_id)
    events = await list_incident_events(db, incident_id)
    return success_response(
        [event_to_item(event).model_dump() for event in events],
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/{incident_id}/evidence", response_model=ApiResponse[list[IncidentEvidenceItem]])
async def get_incident_evidence(incident_id: str, request: Request, db: DbSession, _: CanViewIncidents) -> dict:
    await get_incident_or_404(db, incident_id)
    evidence = await list_incident_evidence(db, incident_id)
    return success_response(
        [evidence_to_item(item).model_dump() for item in evidence],
        request_id=getattr(request.state, "request_id", None),
    )


@router.post("/{incident_id}/comments", response_model=ApiResponse[IncidentCommentItem])
async def create_incident_comment(
    incident_id: str,
    payload: IncidentCommentCreateRequest,
    request: Request,
    db: DbSession,
    current_user: CanCommentIncidents,
) -> dict:
    await get_incident_or_404(db, incident_id)
    comment = IncidentComment(incident_id=incident_id, body=payload.body, created_by=current_user.id)
    db.add(comment)
    await db.flush()
    await write_incident_event(
        db,
        incident_id=incident_id,
        event_type="commented",
        title="新增人工备注",
        detail={"comment_id": comment.id, "body": payload.body},
        created_by=current_user.id,
    )
    await write_audit_log(
        db,
        action="incidents.comment",
        resource_type="incident",
        resource_id=incident_id,
        user_id=current_user.id,
        detail={"comment_id": comment.id},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response(comment_to_item(comment).model_dump(), request_id=getattr(request.state, "request_id", None))


@router.post("/{incident_id}/resolve", response_model=ApiResponse[IncidentDetail])
async def resolve_incident(
    incident_id: str,
    payload: IncidentResolveRequest,
    request: Request,
    db: DbSession,
    current_user: CanManageIncidents,
) -> dict:
    incident = await get_incident_or_404(db, incident_id)
    incident.status = "resolved"
    incident.resolved_at = utc_now()
    if payload.root_cause is not None:
        incident.root_cause = payload.root_cause
    if payload.resolution_summary is not None:
        incident.resolution_summary = payload.resolution_summary
    await write_incident_event(
        db,
        incident_id=incident.id,
        event_type="resolved",
        title="Incident 已解决",
        detail=payload.model_dump(),
        created_by=current_user.id,
    )
    await write_audit_log(
        db,
        action="incidents.resolve",
        resource_type="incident",
        resource_id=incident.id,
        user_id=current_user.id,
        detail=payload.model_dump(),
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    detail = await incident_to_detail(db, incident)
    return success_response(detail.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.post("/{incident_id}/close", response_model=ApiResponse[IncidentDetail])
async def close_incident(incident_id: str, request: Request, db: DbSession, current_user: CanManageIncidents) -> dict:
    incident = await get_incident_or_404(db, incident_id)
    if incident.status in ARCHIVED_INCIDENT_STATUSES:
        raise AppException("已解决或已关闭的 Incident 已归档，不能再次关闭", code=400903, status_code=400)
    incident.status = "closed"
    incident.closed_at = utc_now()
    await write_incident_event(
        db,
        incident_id=incident.id,
        event_type="closed",
        title="Incident 已关闭",
        created_by=current_user.id,
    )
    await write_audit_log(
        db,
        action="incidents.close",
        resource_type="incident",
        resource_id=incident.id,
        user_id=current_user.id,
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    detail = await incident_to_detail(db, incident)
    return success_response(detail.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.get("/{incident_id}/report.md")
async def export_incident_report(incident_id: str, db: DbSession, _: CanViewIncidents) -> Response:
    incident = await get_incident_or_404(db, incident_id)
    markdown = await build_incident_report_markdown(db, incident)
    filename = f"incident-{incident.id}.md"
    return Response(
        content=markdown,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
