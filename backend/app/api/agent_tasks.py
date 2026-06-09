from typing import Annotated

from fastapi import APIRouter, Depends, Request

from backend.app.core.deps import DbSession, require_permission
from backend.app.core.exceptions import AppException
from backend.app.models import User
from backend.app.schemas.response import ApiResponse, success_response
from backend.app.task.task_manager import task_manager
from backend.app.task.task_state import TaskState, TaskStateCreateRequest, TaskStateUpdateRequest


router = APIRouter(prefix="/agent-tasks", tags=["Agent Tasks"])
CanUseAgentTasks = Annotated[User, Depends(require_permission("chat:use"))]


@router.post("", response_model=ApiResponse[TaskState])
async def create_agent_task(
    payload: TaskStateCreateRequest,
    request: Request,
    db: DbSession,
    current_user: CanUseAgentTasks,
) -> dict:
    task = await task_manager.create_task(db, user_id=current_user.id, payload=payload)
    await db.commit()
    return success_response(task.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.get("/{task_id}", response_model=ApiResponse[TaskState])
async def get_agent_task(task_id: str, request: Request, db: DbSession, current_user: CanUseAgentTasks) -> dict:
    task = await task_manager.get_task(db, task_id=task_id, user_id=current_user.id)
    if task is None:
        raise AppException("Agent task not found", code=404902, status_code=404)
    return success_response(task.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.patch("/{task_id}", response_model=ApiResponse[TaskState])
async def update_agent_task(
    task_id: str,
    payload: TaskStateUpdateRequest,
    request: Request,
    db: DbSession,
    current_user: CanUseAgentTasks,
) -> dict:
    task = await task_manager.update_task(
        db,
        task_id=task_id,
        user_id=current_user.id,
        patch=payload.model_dump(exclude_unset=True),
    )
    if task is None:
        raise AppException("Agent task not found", code=404902, status_code=404)
    await db.commit()
    return success_response(task.model_dump(), request_id=getattr(request.state, "request_id", None))
