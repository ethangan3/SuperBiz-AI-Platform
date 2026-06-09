from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import delete, func, select

from backend.app.core.deps import DbSession, require_permission
from backend.app.core.exceptions import AppException
from backend.app.models import (
    Agent,
    AgentEvalCase,
    AgentEvalResult,
    AgentEvalRun,
    AgentEvalSet,
    AgentKnowledgeBase,
    AgentPromptVersion,
    AgentRun,
    AgentTool,
    KnowledgeBase,
    Task,
    Tool,
    User,
)
from backend.app.schemas.agent import (
    AgentAnalyticsItem,
    AgentDetail,
    AgentEvalCaseCreateRequest,
    AgentEvalCaseItem,
    AgentEvalResultItem,
    AgentEvalRunCreateRequest,
    AgentEvalRunItem,
    AgentEvalSetCreateRequest,
    AgentEvalSetItem,
    AgentKnowledgeBaseBindRequest,
    AgentKnowledgeBaseBindingItem,
    AgentLifecycleUpdateRequest,
    AgentListItem,
    AgentPromptVersionItem,
    AgentRunItem,
    AgentStatusUpdateRequest,
    AgentToolBindRequest,
    AgentToolBindingItem,
    AgentUpdateRequest,
)
from backend.app.schemas.pagination import PageResponse, build_page_response, normalize_pagination, page_offset
from backend.app.schemas.response import ApiResponse, success_response
from backend.app.services.agent_governance import (
    build_agent_run_analytics,
    create_prompt_version,
    ensure_prompt_version,
)
from backend.app.services.audit import write_audit_log
from backend.app.services.task_events import write_task_event
from backend.app.services.task_queue import enqueue_agent_evaluation

router = APIRouter(prefix="/agents", tags=["Agents"])
CanRunAgent = Annotated[User, Depends(require_permission("agents:run"))]
CanManageAgent = Annotated[User, Depends(require_permission("agents:manage"))]
CanEvaluateAgent = Annotated[User, Depends(require_permission("agents:evaluate"))]
CanPublishAgent = Annotated[User, Depends(require_permission("agents:publish"))]
CanViewAgentAnalytics = Annotated[User, Depends(require_permission("agents:analytics"))]


def utc_now() -> datetime:
    return datetime.now(UTC)


def dump_response(model) -> dict:
    return model.model_dump(by_alias=True)


async def get_agent_or_404(db: DbSession, agent_id: str) -> Agent:
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    if agent is None:
        raise AppException("Agent not found", code=404501, status_code=404)
    return agent


async def get_prompt_version_or_404(
    db: DbSession,
    *,
    agent_id: str,
    version_id: str,
) -> AgentPromptVersion:
    result = await db.execute(
        select(AgentPromptVersion).where(
            AgentPromptVersion.id == version_id,
            AgentPromptVersion.agent_id == agent_id,
        )
    )
    version = result.scalar_one_or_none()
    if version is None:
        raise AppException("Agent prompt version not found", code=404502, status_code=404)
    return version


async def get_eval_set_or_404(db: DbSession, *, agent_id: str, eval_set_id: str) -> AgentEvalSet:
    result = await db.execute(
        select(AgentEvalSet).where(
            AgentEvalSet.id == eval_set_id,
            AgentEvalSet.agent_id == agent_id,
        )
    )
    eval_set = result.scalar_one_or_none()
    if eval_set is None:
        raise AppException("Agent eval set not found", code=404503, status_code=404)
    return eval_set


async def get_agent_run_count(db: DbSession, agent_id: str) -> int:
    result = await db.execute(select(func.count(AgentRun.id)).where(AgentRun.agent_id == agent_id))
    return int(result.scalar_one())


async def get_agent_last_run_at(db: DbSession, agent_id: str):
    result = await db.execute(select(func.max(AgentRun.created_at)).where(AgentRun.agent_id == agent_id))
    return result.scalar_one_or_none()


async def get_bound_knowledge_bases(db: DbSession, agent_id: str) -> list[KnowledgeBase]:
    result = await db.execute(
        select(KnowledgeBase)
        .join(AgentKnowledgeBase, AgentKnowledgeBase.knowledge_base_id == KnowledgeBase.id)
        .where(AgentKnowledgeBase.agent_id == agent_id)
        .order_by(KnowledgeBase.updated_at.desc())
    )
    return list(result.scalars().all())


async def get_bound_tools(db: DbSession, agent_id: str) -> list[Tool]:
    result = await db.execute(
        select(Tool)
        .join(AgentTool, AgentTool.tool_id == Tool.id)
        .where(AgentTool.agent_id == agent_id)
        .order_by(Tool.updated_at.desc())
    )
    return list(result.scalars().all())


async def get_recent_agent_runs(
    db: DbSession,
    agent_id: str,
    limit: int = 10,
    *,
    offset: int = 0,
    status: str | None = None,
) -> list[AgentRun]:
    statement = select(AgentRun).where(AgentRun.agent_id == agent_id).order_by(AgentRun.created_at.desc())
    if status:
        statement = statement.where(AgentRun.status == status)
    result = await db.execute(statement.offset(offset).limit(limit))
    return list(result.scalars().all())


async def count_eval_cases(db: DbSession, eval_set_id: str) -> int:
    result = await db.execute(select(func.count(AgentEvalCase.id)).where(AgentEvalCase.eval_set_id == eval_set_id))
    return int(result.scalar_one())


def to_agent_kb_item(knowledge_base: KnowledgeBase) -> AgentKnowledgeBaseBindingItem:
    return AgentKnowledgeBaseBindingItem(
        id=knowledge_base.id,
        name=knowledge_base.name,
        description=knowledge_base.description,
        visibility=knowledge_base.visibility,
    )


def to_agent_tool_item(tool: Tool) -> AgentToolBindingItem:
    return AgentToolBindingItem(
        id=tool.id,
        name=tool.name,
        description=tool.description,
        status=tool.status,
    )


def to_agent_run_item(run: AgentRun) -> AgentRunItem:
    return AgentRunItem(
        id=run.id,
        agent_id=run.agent_id,
        user_id=run.user_id,
        session_id=run.session_id,
        status=run.status,
        input_summary=run.input_summary,
        output_summary=run.output_summary,
        model=run.model,
        prompt_version_id=run.prompt_version_id,
        source_count=run.source_count,
        duration_ms=run.duration_ms,
        input_tokens=run.input_tokens,
        output_tokens=run.output_tokens,
        total_tokens=run.total_tokens,
        estimated_cost=run.estimated_cost,
        tool_call_count=run.tool_call_count,
        error_message=run.error_message,
        run_metadata=run.run_metadata,
        created_at=run.created_at,
        completed_at=run.completed_at,
    )


def to_prompt_version_item(version: AgentPromptVersion) -> AgentPromptVersionItem:
    return AgentPromptVersionItem(
        id=version.id,
        agent_id=version.agent_id,
        version=version.version,
        system_prompt=version.system_prompt,
        model_config=version.model_config,
        change_note=version.change_note,
        created_by=version.created_by,
        created_at=version.created_at,
    )


async def to_agent_list_item(db: DbSession, agent: Agent) -> AgentListItem:
    knowledge_bases = await get_bound_knowledge_bases(db, agent.id)
    tools = await get_bound_tools(db, agent.id)
    return AgentListItem(
        id=agent.id,
        code=agent.code,
        name=agent.name,
        description=agent.description,
        status=agent.status,
        lifecycle_status=agent.lifecycle_status,
        model_settings=agent.model_config,
        knowledge_base_count=len(knowledge_bases),
        tool_count=len(tools),
        run_count=await get_agent_run_count(db, agent.id),
        last_run_at=await get_agent_last_run_at(db, agent.id),
        created_at=agent.created_at,
        updated_at=agent.updated_at,
    )


async def to_agent_detail(db: DbSession, agent: Agent) -> AgentDetail:
    base = await to_agent_list_item(db, agent)
    knowledge_bases = await get_bound_knowledge_bases(db, agent.id)
    tools = await get_bound_tools(db, agent.id)
    runs = await get_recent_agent_runs(db, agent.id)
    return AgentDetail(
        **base.model_dump(),
        system_prompt=agent.system_prompt,
        knowledge_bases=[to_agent_kb_item(item) for item in knowledge_bases],
        tools=[to_agent_tool_item(item) for item in tools],
        recent_runs=[to_agent_run_item(item) for item in runs],
    )


async def to_eval_set_item(db: DbSession, eval_set: AgentEvalSet) -> AgentEvalSetItem:
    return AgentEvalSetItem(
        id=eval_set.id,
        agent_id=eval_set.agent_id,
        name=eval_set.name,
        description=eval_set.description,
        case_count=await count_eval_cases(db, eval_set.id),
        created_by=eval_set.created_by,
        created_at=eval_set.created_at,
        updated_at=eval_set.updated_at,
    )


def to_eval_case_item(eval_case: AgentEvalCase) -> AgentEvalCaseItem:
    return AgentEvalCaseItem(
        id=eval_case.id,
        eval_set_id=eval_case.eval_set_id,
        input=eval_case.input,
        expected_output=eval_case.expected_output,
        expected_sources=eval_case.expected_sources,
        should_call_tools=eval_case.should_call_tools,
        tags=eval_case.tags,
        created_at=eval_case.created_at,
        updated_at=eval_case.updated_at,
    )


def to_eval_result_item(result: AgentEvalResult) -> AgentEvalResultItem:
    return AgentEvalResultItem(
        id=result.id,
        run_id=result.run_id,
        case_id=result.case_id,
        actual_output=result.actual_output,
        sources=result.sources,
        tool_calls=result.tool_calls,
        passed=result.passed,
        score=result.score,
        reason=result.reason,
        metrics=result.metrics,
        created_at=result.created_at,
    )


async def to_eval_run_item(db: DbSession, run: AgentEvalRun, *, include_results: bool = False) -> AgentEvalRunItem:
    results: list[AgentEvalResultItem] = []
    if include_results:
        result_rows = await db.execute(
            select(AgentEvalResult).where(AgentEvalResult.run_id == run.id).order_by(AgentEvalResult.created_at.asc())
        )
        results = [to_eval_result_item(item) for item in result_rows.scalars().all()]

    return AgentEvalRunItem(
        id=run.id,
        eval_set_id=run.eval_set_id,
        agent_id=run.agent_id,
        status=run.status,
        summary=run.summary,
        score=run.score,
        task_id=run.task_id,
        created_by=run.created_by,
        created_at=run.created_at,
        started_at=run.started_at,
        completed_at=run.completed_at,
        results=results,
    )


async def validate_knowledge_base_ids(db: DbSession, knowledge_base_ids: list[str]) -> None:
    if not knowledge_base_ids:
        return
    result = await db.execute(select(KnowledgeBase.id).where(KnowledgeBase.id.in_(knowledge_base_ids)))
    found_ids = set(result.scalars().all())
    missing_ids = [item for item in knowledge_base_ids if item not in found_ids]
    if missing_ids:
        raise AppException(f"Knowledge bases not found: {', '.join(missing_ids)}", code=404303, status_code=404)


async def validate_tool_ids(db: DbSession, tool_ids: list[str]) -> None:
    if not tool_ids:
        return
    result = await db.execute(select(Tool.id).where(Tool.id.in_(tool_ids)))
    found_ids = set(result.scalars().all())
    missing_ids = [item for item in tool_ids if item not in found_ids]
    if missing_ids:
        raise AppException(f"Tools not found: {', '.join(missing_ids)}", code=404601, status_code=404)


async def set_lifecycle_status(
    *,
    db: DbSession,
    agent: Agent,
    lifecycle_status: str,
    current_user: User,
    request: Request,
    audit_action: str,
) -> None:
    if lifecycle_status == "published" and not agent.system_prompt.strip():
        raise AppException("Agent system prompt is required before publish", code=400501, status_code=400)
    agent.lifecycle_status = lifecycle_status
    if lifecycle_status == "disabled":
        agent.status = "disabled"
    await write_audit_log(
        db,
        action=audit_action,
        resource_type="agent",
        resource_id=agent.id,
        user_id=current_user.id,
        detail={"lifecycle_status": lifecycle_status, "status": agent.status},
        ip_address=request.client.host if request.client else None,
    )


@router.get("", response_model=ApiResponse[list[AgentListItem]])
async def list_agents(request: Request, db: DbSession, _: CanRunAgent) -> dict:
    result = await db.execute(select(Agent).order_by(Agent.created_at.asc()))
    items = [dump_response(await to_agent_list_item(db, agent)) for agent in result.scalars().all()]
    return success_response(items, request_id=getattr(request.state, "request_id", None))


@router.get("/tools", response_model=ApiResponse[list[AgentToolBindingItem]])
async def list_available_tools(request: Request, db: DbSession, _: CanRunAgent) -> dict:
    result = await db.execute(select(Tool).order_by(Tool.updated_at.desc()))
    items = [dump_response(to_agent_tool_item(tool)) for tool in result.scalars().all()]
    return success_response(items, request_id=getattr(request.state, "request_id", None))


@router.get("/{agent_id}", response_model=ApiResponse[AgentDetail])
async def get_agent(agent_id: str, request: Request, db: DbSession, _: CanRunAgent) -> dict:
    agent = await get_agent_or_404(db, agent_id)
    return success_response(
        dump_response(await to_agent_detail(db, agent)),
        request_id=getattr(request.state, "request_id", None),
    )


@router.patch("/{agent_id}", response_model=ApiResponse[AgentDetail])
async def update_agent(
    agent_id: str,
    payload: AgentUpdateRequest,
    request: Request,
    db: DbSession,
    current_user: CanManageAgent,
) -> dict:
    agent = await get_agent_or_404(db, agent_id)
    update_data = payload.model_dump(exclude_unset=True, by_alias=True)
    prompt_changed = False
    prompt_version_id: str | None = None

    if payload.name is not None:
        agent.name = payload.name
    if "description" in update_data:
        agent.description = payload.description
    if payload.system_prompt is not None and payload.system_prompt != agent.system_prompt:
        agent.system_prompt = payload.system_prompt
        prompt_changed = True
    if payload.model_settings is not None and payload.model_settings != agent.model_config:
        agent.model_config = payload.model_settings
        prompt_changed = True

    if prompt_changed:
        prompt_version = await create_prompt_version(
            db,
            agent,
            created_by=current_user.id,
            change_note=payload.change_note or "Agent prompt or model config updated",
        )
        prompt_version_id = prompt_version.id

    audit_detail = {**update_data, "prompt_version_id": prompt_version_id}
    await write_audit_log(
        db,
        action="agent.update",
        resource_type="agent",
        resource_id=agent.id,
        user_id=current_user.id,
        detail=audit_detail,
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response(
        dump_response(await to_agent_detail(db, agent)),
        request_id=getattr(request.state, "request_id", None),
    )


@router.patch("/{agent_id}/status", response_model=ApiResponse[AgentDetail])
async def update_agent_status(
    agent_id: str,
    payload: AgentStatusUpdateRequest,
    request: Request,
    db: DbSession,
    current_user: CanManageAgent,
) -> dict:
    agent = await get_agent_or_404(db, agent_id)
    agent.status = payload.status
    await write_audit_log(
        db,
        action="agent.status_update",
        resource_type="agent",
        resource_id=agent.id,
        user_id=current_user.id,
        detail={"status": payload.status},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response(
        dump_response(await to_agent_detail(db, agent)),
        request_id=getattr(request.state, "request_id", None),
    )


@router.patch("/{agent_id}/lifecycle", response_model=ApiResponse[AgentDetail])
async def update_agent_lifecycle(
    agent_id: str,
    payload: AgentLifecycleUpdateRequest,
    request: Request,
    db: DbSession,
    current_user: CanPublishAgent,
) -> dict:
    agent = await get_agent_or_404(db, agent_id)
    await set_lifecycle_status(
        db=db,
        agent=agent,
        lifecycle_status=payload.lifecycle_status,
        current_user=current_user,
        request=request,
        audit_action="agent.lifecycle_update",
    )
    await db.commit()
    return success_response(
        dump_response(await to_agent_detail(db, agent)),
        request_id=getattr(request.state, "request_id", None),
    )


@router.post("/{agent_id}/publish", response_model=ApiResponse[AgentDetail])
async def publish_agent(agent_id: str, request: Request, db: DbSession, current_user: CanPublishAgent) -> dict:
    agent = await get_agent_or_404(db, agent_id)
    await ensure_prompt_version(db, agent)
    await set_lifecycle_status(
        db=db,
        agent=agent,
        lifecycle_status="published",
        current_user=current_user,
        request=request,
        audit_action="agent.publish",
    )
    await db.commit()
    return success_response(
        dump_response(await to_agent_detail(db, agent)),
        request_id=getattr(request.state, "request_id", None),
    )


@router.post("/{agent_id}/unpublish", response_model=ApiResponse[AgentDetail])
async def unpublish_agent(agent_id: str, request: Request, db: DbSession, current_user: CanPublishAgent) -> dict:
    agent = await get_agent_or_404(db, agent_id)
    await set_lifecycle_status(
        db=db,
        agent=agent,
        lifecycle_status="testing",
        current_user=current_user,
        request=request,
        audit_action="agent.unpublish",
    )
    await db.commit()
    return success_response(
        dump_response(await to_agent_detail(db, agent)),
        request_id=getattr(request.state, "request_id", None),
    )


@router.post("/{agent_id}/archive", response_model=ApiResponse[AgentDetail])
async def archive_agent(agent_id: str, request: Request, db: DbSession, current_user: CanPublishAgent) -> dict:
    agent = await get_agent_or_404(db, agent_id)
    await set_lifecycle_status(
        db=db,
        agent=agent,
        lifecycle_status="disabled",
        current_user=current_user,
        request=request,
        audit_action="agent.archive",
    )
    await db.commit()
    return success_response(
        dump_response(await to_agent_detail(db, agent)),
        request_id=getattr(request.state, "request_id", None),
    )


@router.put("/{agent_id}/knowledge-bases", response_model=ApiResponse[AgentDetail])
async def bind_agent_knowledge_bases(
    agent_id: str,
    payload: AgentKnowledgeBaseBindRequest,
    request: Request,
    db: DbSession,
    current_user: CanManageAgent,
) -> dict:
    agent = await get_agent_or_404(db, agent_id)
    knowledge_base_ids = list(dict.fromkeys(payload.knowledge_base_ids))
    await validate_knowledge_base_ids(db, knowledge_base_ids)

    await db.execute(delete(AgentKnowledgeBase).where(AgentKnowledgeBase.agent_id == agent.id))
    for knowledge_base_id in knowledge_base_ids:
        db.add(AgentKnowledgeBase(agent_id=agent.id, knowledge_base_id=knowledge_base_id))

    await write_audit_log(
        db,
        action="agent.bind_knowledge_bases",
        resource_type="agent",
        resource_id=agent.id,
        user_id=current_user.id,
        detail={"knowledge_base_ids": knowledge_base_ids},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response(
        dump_response(await to_agent_detail(db, agent)),
        request_id=getattr(request.state, "request_id", None),
    )


@router.put("/{agent_id}/tools", response_model=ApiResponse[AgentDetail])
async def bind_agent_tools(
    agent_id: str,
    payload: AgentToolBindRequest,
    request: Request,
    db: DbSession,
    current_user: CanManageAgent,
) -> dict:
    agent = await get_agent_or_404(db, agent_id)
    tool_ids = list(dict.fromkeys(payload.tool_ids))
    await validate_tool_ids(db, tool_ids)

    await db.execute(delete(AgentTool).where(AgentTool.agent_id == agent.id))
    for tool_id in tool_ids:
        db.add(AgentTool(agent_id=agent.id, tool_id=tool_id))

    await write_audit_log(
        db,
        action="agent.bind_tools",
        resource_type="agent",
        resource_id=agent.id,
        user_id=current_user.id,
        detail={"tool_ids": tool_ids},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response(
        dump_response(await to_agent_detail(db, agent)),
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/{agent_id}/runs", response_model=ApiResponse[list[AgentRunItem] | PageResponse[AgentRunItem]])
async def list_agent_runs(
    agent_id: str,
    request: Request,
    db: DbSession,
    _: CanRunAgent,
    limit: int = Query(default=50, ge=1, le=500),
    paged: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
) -> dict:
    await get_agent_or_404(db, agent_id)
    if paged:
        normalized_page, normalized_size = normalize_pagination(page, page_size)
        count_statement = select(func.count(AgentRun.id)).where(AgentRun.agent_id == agent_id)
        if status:
            count_statement = count_statement.where(AgentRun.status == status)
        total_result = await db.execute(count_statement)
        total = int(total_result.scalar_one())
        runs = await get_recent_agent_runs(
            db,
            agent_id,
            limit=normalized_size,
            offset=page_offset(normalized_page, normalized_size),
            status=status,
        )
        data = build_page_response(
            [dump_response(to_agent_run_item(run)) for run in runs],
            total=total,
            page=normalized_page,
            page_size=normalized_size,
        )
        return success_response(data.model_dump(), request_id=getattr(request.state, "request_id", None))

    runs = await get_recent_agent_runs(db, agent_id, limit=limit, status=status)
    return success_response(
        [dump_response(to_agent_run_item(run)) for run in runs],
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/{agent_id}/analytics", response_model=ApiResponse[AgentAnalyticsItem])
async def get_agent_analytics(agent_id: str, request: Request, db: DbSession, _: CanViewAgentAnalytics) -> dict:
    await get_agent_or_404(db, agent_id)
    result = await db.execute(
        select(AgentRun)
        .where(AgentRun.agent_id == agent_id)
        .order_by(AgentRun.created_at.desc())
        .limit(1000)
    )
    analytics = AgentAnalyticsItem(**build_agent_run_analytics(list(result.scalars().all())))
    return success_response(analytics.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.get("/{agent_id}/prompt-versions", response_model=ApiResponse[list[AgentPromptVersionItem]])
async def list_prompt_versions(agent_id: str, request: Request, db: DbSession, _: CanManageAgent) -> dict:
    agent = await get_agent_or_404(db, agent_id)
    await ensure_prompt_version(db, agent)
    await db.commit()
    result = await db.execute(
        select(AgentPromptVersion)
        .where(AgentPromptVersion.agent_id == agent_id)
        .order_by(AgentPromptVersion.version.desc())
    )
    versions = [dump_response(to_prompt_version_item(item)) for item in result.scalars().all()]
    return success_response(versions, request_id=getattr(request.state, "request_id", None))


@router.get("/{agent_id}/prompt-versions/{version_id}", response_model=ApiResponse[AgentPromptVersionItem])
async def get_prompt_version(
    agent_id: str,
    version_id: str,
    request: Request,
    db: DbSession,
    _: CanManageAgent,
) -> dict:
    await get_agent_or_404(db, agent_id)
    version = await get_prompt_version_or_404(db, agent_id=agent_id, version_id=version_id)
    return success_response(dump_response(to_prompt_version_item(version)), request_id=getattr(request.state, "request_id", None))


@router.post("/{agent_id}/prompt-versions/{version_id}/rollback", response_model=ApiResponse[AgentDetail])
async def rollback_prompt_version(
    agent_id: str,
    version_id: str,
    request: Request,
    db: DbSession,
    current_user: CanManageAgent,
) -> dict:
    agent = await get_agent_or_404(db, agent_id)
    version = await get_prompt_version_or_404(db, agent_id=agent_id, version_id=version_id)
    agent.system_prompt = version.system_prompt
    agent.model_config = version.model_config
    new_version = await create_prompt_version(
        db,
        agent,
        created_by=current_user.id,
        change_note=f"Rollback to v{version.version}",
    )
    await write_audit_log(
        db,
        action="agent.prompt_rollback",
        resource_type="agent",
        resource_id=agent.id,
        user_id=current_user.id,
        detail={"from_version_id": version.id, "new_version_id": new_version.id},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response(
        dump_response(await to_agent_detail(db, agent)),
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/{agent_id}/eval-sets", response_model=ApiResponse[list[AgentEvalSetItem]])
async def list_eval_sets(agent_id: str, request: Request, db: DbSession, _: CanEvaluateAgent) -> dict:
    await get_agent_or_404(db, agent_id)
    result = await db.execute(
        select(AgentEvalSet).where(AgentEvalSet.agent_id == agent_id).order_by(AgentEvalSet.created_at.desc())
    )
    data = [dump_response(await to_eval_set_item(db, item)) for item in result.scalars().all()]
    return success_response(data, request_id=getattr(request.state, "request_id", None))


@router.post("/{agent_id}/eval-sets", response_model=ApiResponse[AgentEvalSetItem])
async def create_eval_set(
    agent_id: str,
    payload: AgentEvalSetCreateRequest,
    request: Request,
    db: DbSession,
    current_user: CanEvaluateAgent,
) -> dict:
    await get_agent_or_404(db, agent_id)
    eval_set = AgentEvalSet(
        agent_id=agent_id,
        name=payload.name,
        description=payload.description,
        created_by=current_user.id,
    )
    db.add(eval_set)
    await db.flush()
    await write_audit_log(
        db,
        action="agent.eval_set_create",
        resource_type="agent_eval_set",
        resource_id=eval_set.id,
        user_id=current_user.id,
        detail=payload.model_dump(),
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response(
        dump_response(await to_eval_set_item(db, eval_set)),
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/{agent_id}/eval-sets/{eval_set_id}/cases", response_model=ApiResponse[list[AgentEvalCaseItem]])
async def list_eval_cases(
    agent_id: str,
    eval_set_id: str,
    request: Request,
    db: DbSession,
    _: CanEvaluateAgent,
) -> dict:
    await get_eval_set_or_404(db, agent_id=agent_id, eval_set_id=eval_set_id)
    result = await db.execute(
        select(AgentEvalCase).where(AgentEvalCase.eval_set_id == eval_set_id).order_by(AgentEvalCase.created_at.asc())
    )
    return success_response(
        [to_eval_case_item(item).model_dump() for item in result.scalars().all()],
        request_id=getattr(request.state, "request_id", None),
    )


@router.post("/{agent_id}/eval-sets/{eval_set_id}/cases", response_model=ApiResponse[AgentEvalCaseItem])
async def create_eval_case(
    agent_id: str,
    eval_set_id: str,
    payload: AgentEvalCaseCreateRequest,
    request: Request,
    db: DbSession,
    current_user: CanEvaluateAgent,
) -> dict:
    await get_eval_set_or_404(db, agent_id=agent_id, eval_set_id=eval_set_id)
    eval_case = AgentEvalCase(
        eval_set_id=eval_set_id,
        input=payload.input,
        expected_output=payload.expected_output,
        expected_sources=payload.expected_sources,
        should_call_tools=payload.should_call_tools,
        tags=payload.tags,
    )
    db.add(eval_case)
    await db.flush()
    await write_audit_log(
        db,
        action="agent.eval_case_create",
        resource_type="agent_eval_case",
        resource_id=eval_case.id,
        user_id=current_user.id,
        detail=payload.model_dump(),
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response(to_eval_case_item(eval_case).model_dump(), request_id=getattr(request.state, "request_id", None))


@router.post("/{agent_id}/eval-sets/{eval_set_id}/runs", response_model=ApiResponse[AgentEvalRunItem])
async def run_eval_set(
    agent_id: str,
    eval_set_id: str,
    payload: AgentEvalRunCreateRequest,
    request: Request,
    db: DbSession,
    current_user: CanEvaluateAgent,
) -> dict:
    agent = await get_agent_or_404(db, agent_id)
    eval_set = await get_eval_set_or_404(db, agent_id=agent_id, eval_set_id=eval_set_id)
    case_count = await count_eval_cases(db, eval_set.id)
    if case_count == 0:
        raise AppException("Agent eval set has no cases", code=400502, status_code=400)

    run_id = str(uuid4())
    run = AgentEvalRun(
        id=run_id,
        eval_set_id=eval_set.id,
        agent_id=agent.id,
        status="pending",
        summary={"case_count": case_count},
        created_by=current_user.id,
    )
    task = Task(
        task_type="agent_evaluation",
        status="pending",
        progress=0,
        title=f"Agent evaluation: {agent.name} / {eval_set.name}",
        payload={"run_id": run_id, "agent_id": agent.id, "eval_set_id": eval_set.id, "top_k": payload.top_k},
        created_by=current_user.id,
    )
    db.add(run)
    db.add(task)
    await db.flush()
    run.task_id = task.id
    await write_audit_log(
        db,
        action="agent.eval_run_create",
        resource_type="agent_eval_run",
        resource_id=run.id,
        user_id=current_user.id,
        detail={"eval_set_id": eval_set_id, "case_count": case_count, "top_k": payload.top_k},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()

    try:
        job_id = await enqueue_agent_evaluation(run.id, task.id)
    except Exception as exc:
        run.status = "failed"
        run.summary = {"error": str(exc), "case_count": case_count}
        run.completed_at = utc_now()
        task.status = "failed"
        task.progress = 100
        task.error_message = f"Agent evaluation enqueue failed: {exc}"
        task.completed_at = utc_now()
        await db.commit()
        raise

    task.status = "queued"
    task.queued_at = utc_now()
    task.worker_job_id = job_id
    await write_task_event(
        db,
        source="task",
        task_id=task.id,
        event_type="queued",
        title="Agent evaluation task queued",
        detail={"worker_job_id": job_id, "run_id": run.id},
    )
    await db.commit()
    return success_response(
        (await to_eval_run_item(db, run)).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/{agent_id}/eval-runs/{run_id}", response_model=ApiResponse[AgentEvalRunItem])
async def get_eval_run(
    agent_id: str,
    run_id: str,
    request: Request,
    db: DbSession,
    _: CanEvaluateAgent,
) -> dict:
    await get_agent_or_404(db, agent_id)
    run = await db.get(AgentEvalRun, run_id)
    if run is None or run.agent_id != agent_id:
        raise AppException("Agent eval run not found", code=404504, status_code=404)
    return success_response(
        (await to_eval_run_item(db, run, include_results=True)).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )
