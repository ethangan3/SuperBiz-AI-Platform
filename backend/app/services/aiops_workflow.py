from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models import (
    AIOpsDiagnosisTask,
    Incident,
    IncidentComment,
    IncidentEvent,
    IncidentEvidence,
)
from backend.app.services.task_events import write_task_event
from backend.app.services.task_queue import enqueue_aiops_diagnosis


def utc_now() -> datetime:
    return datetime.now(UTC)


async def write_incident_event(
    db: AsyncSession,
    *,
    incident_id: str,
    event_type: str,
    title: str,
    detail: dict[str, Any] | None = None,
    created_by: str | None = None,
) -> IncidentEvent:
    event = IncidentEvent(
        incident_id=incident_id,
        event_type=event_type,
        title=title,
        detail=detail or {},
        created_by=created_by,
    )
    db.add(event)
    await db.flush()
    return event


async def create_incident_diagnosis(
    db: AsyncSession,
    *,
    incident: Incident,
    user_id: str,
) -> AIOpsDiagnosisTask:
    task = AIOpsDiagnosisTask(
        incident_id=incident.id,
        cluster=incident.cluster,
        namespace=incident.namespace,
        service_name=incident.service_name,
        alert_name=incident.alert_name,
        time_range=incident.time_range,
        problem_description=incident.description,
        created_by=user_id,
    )
    db.add(task)
    await db.flush()

    incident.status = "diagnosing"
    incident.current_diagnosis_task_id = task.id
    await write_incident_event(
        db,
        incident_id=incident.id,
        event_type="diagnosis_created",
        title="AIOps 诊断任务已创建",
        detail={"task_id": task.id},
        created_by=user_id,
    )
    await db.commit()

    try:
        job_id = await enqueue_aiops_diagnosis(task.id, user_id)
    except Exception:
        task.status = "failed"
        task.progress = 100
        task.error_message = "诊断任务入队失败"
        incident.status = "open"
        await write_incident_event(
            db,
            incident_id=incident.id,
            event_type="diagnosis_enqueue_failed",
            title="AIOps 诊断任务入队失败",
            detail={"task_id": task.id},
            created_by=user_id,
        )
        await db.commit()
        raise

    task.status = "queued"
    task.progress = 0
    task.queued_at = utc_now()
    task.worker_job_id = job_id

    await write_incident_event(
        db,
        incident_id=incident.id,
        event_type="diagnosis_queued",
        title="AIOps 诊断任务已入队",
        detail={"task_id": task.id, "worker_job_id": job_id},
        created_by=user_id,
    )
    await write_task_event(
        db,
        source="aiops",
        task_id=task.id,
        event_type="queued",
        title="Incident AIOps 诊断任务已入队",
        detail={"incident_id": incident.id, "worker_job_id": job_id},
    )
    return task


async def archive_diagnosis_result(db: AsyncSession, task: AIOpsDiagnosisTask) -> None:
    if not task.incident_id:
        return

    incident = await db.get(Incident, task.incident_id)
    if incident is None:
        return

    incident.current_diagnosis_task_id = task.id
    if task.status == "success":
        incident.status = "mitigating"
        incident.impact_summary = incident.impact_summary or build_impact_summary(task)
        await archive_evidence(db, incident=incident, task=task)
        await write_incident_event(
            db,
            incident_id=incident.id,
            event_type="diagnosis_completed",
            title="AIOps 诊断完成",
            detail={
                "task_id": task.id,
                "evidence_count": len(task.evidence),
                "report": task.report,
            },
            created_by=task.created_by,
        )
    elif task.status in {"failed", "timeout", "canceled"}:
        if incident.status == "diagnosing":
            incident.status = "open"
        await write_incident_event(
            db,
            incident_id=incident.id,
            event_type=f"diagnosis_{task.status}",
            title="AIOps 诊断未完成",
            detail={"task_id": task.id, "status": task.status, "error_message": task.error_message},
            created_by=task.created_by,
        )


async def archive_evidence(db: AsyncSession, *, incident: Incident, task: AIOpsDiagnosisTask) -> None:
    for item in task.evidence:
        if not isinstance(item, dict):
            continue
        payload = item.get("payload") if isinstance(item, dict) else None
        if not isinstance(payload, dict):
            payload = {}
        source = str(payload.get("source") or item.get("tool_name") or "unknown")
        severity = str(payload.get("severity") or "info")
        confidence = payload.get("confidence")
        db.add(
            IncidentEvidence(
                incident_id=incident.id,
                diagnosis_task_id=task.id,
                source=source,
                title=str(item.get("title") or item.get("tool_name") or "诊断证据"),
                summary=str(item.get("summary") or payload.get("summary") or ""),
                severity=severity,
                confidence=normalize_confidence(confidence),
                payload=item,
            )
        )
    await db.flush()


def normalize_confidence(value: Any) -> int:
    if isinstance(value, int | float):
        score = int(value * 100) if 0 <= value <= 1 else int(value)
        return max(0, min(score, 100))
    return 70


def build_impact_summary(task: AIOpsDiagnosisTask) -> str:
    return f"{task.service_name} / {task.alert_name} 诊断产生 {len(task.evidence)} 条证据。"


async def build_incident_report_markdown(db: AsyncSession, incident: Incident) -> str:
    events = await list_incident_events(db, incident.id)
    evidence = await list_incident_evidence(db, incident.id)
    comments = await list_incident_comments(db, incident.id)

    lines = [
        f"# {incident.title}",
        "",
        "## 基础信息",
        f"- 状态: {incident.status}",
        f"- 严重级别: {incident.severity}",
        f"- 服务: {incident.service_name}",
        f"- 告警: {incident.alert_name}",
        f"- 集群: {incident.cluster or '-'}",
        f"- 命名空间: {incident.namespace or '-'}",
        "",
        "## 问题描述",
        incident.description or "-",
        "",
        "## 影响与根因",
        f"- 影响: {incident.impact_summary or '-'}",
        f"- 根因: {incident.root_cause or '-'}",
        f"- 处置: {incident.resolution_summary or '-'}",
        "",
        "## 关键证据",
    ]
    if evidence:
        for item in evidence:
            lines.append(f"- [{item.severity}] {item.title}: {item.summary or '-'}")
    else:
        lines.append("- 暂无证据")

    lines.extend(["", "## 时间线"])
    if events:
        for event in events:
            lines.append(f"- {event.created_at.isoformat()} {event.event_type}: {event.title}")
    else:
        lines.append("- 暂无事件")

    lines.extend(["", "## 备注"])
    if comments:
        for comment in comments:
            lines.append(f"- {comment.created_at.isoformat()} {comment.body}")
    else:
        lines.append("- 暂无备注")

    return "\n".join(lines) + "\n"


async def list_incident_events(db: AsyncSession, incident_id: str) -> list[IncidentEvent]:
    result = await db.execute(
        select(IncidentEvent).where(IncidentEvent.incident_id == incident_id).order_by(IncidentEvent.created_at.asc())
    )
    return list(result.scalars().all())


async def list_incident_evidence(db: AsyncSession, incident_id: str) -> list[IncidentEvidence]:
    result = await db.execute(
        select(IncidentEvidence)
        .where(IncidentEvidence.incident_id == incident_id)
        .order_by(IncidentEvidence.created_at.asc())
    )
    return list(result.scalars().all())


async def list_incident_comments(db: AsyncSession, incident_id: str) -> list[IncidentComment]:
    result = await db.execute(
        select(IncidentComment)
        .where(IncidentComment.incident_id == incident_id)
        .order_by(IncidentComment.created_at.asc())
    )
    return list(result.scalars().all())


async def count_incident_children(db: AsyncSession, incident_id: str) -> tuple[int, int, int]:
    event_result = await db.execute(select(func.count(IncidentEvent.id)).where(IncidentEvent.incident_id == incident_id))
    evidence_result = await db.execute(
        select(func.count(IncidentEvidence.id)).where(IncidentEvidence.incident_id == incident_id)
    )
    comment_result = await db.execute(
        select(func.count(IncidentComment.id)).where(IncidentComment.incident_id == incident_id)
    )
    return int(event_result.scalar_one()), int(evidence_result.scalar_one()), int(comment_result.scalar_one())
