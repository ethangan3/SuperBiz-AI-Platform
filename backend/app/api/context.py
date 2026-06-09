from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from backend.app.context.context_assembler import context_assembler
from backend.app.context.policy import context_policy
from backend.app.context.schemas import Message, RequestContext
from backend.app.core.config import get_settings
from backend.app.core.deps import DbSession, require_permission
from backend.app.memory.retriever import memory_retriever
from backend.app.models import ChatMessage, ChatSession, User
from backend.app.schemas.response import ApiResponse, success_response
from backend.app.session.session_store import session_store
from backend.app.task.task_manager import task_manager


router = APIRouter(prefix="/context", tags=["Context"])
CanPreviewContext = Annotated[User, Depends(require_permission("chat:use"))]


class ContextPreviewRequest(BaseModel):
    session_id: str
    query: str = Field(min_length=1, max_length=4000)
    system_prompt: str = "You are SuperBiz Agent."
    top_k: int = Field(default=5, ge=1, le=20)
    memory_types: list[str] | None = None


def chat_message_to_context_message(message: ChatMessage) -> Message:
    return Message(
        role=message.role,  # type: ignore[arg-type]
        content=message.content,
        metadata=message.message_metadata,
        created_at=message.created_at,
    )


@router.post("/preview", response_model=ApiResponse[dict])
async def preview_context(
    payload: ContextPreviewRequest,
    request: Request,
    db: DbSession,
    current_user: CanPreviewContext,
) -> dict:
    session = await db.get(ChatSession, payload.session_id)
    if session is None or session.user_id != current_user.id:
        from backend.app.core.exceptions import AppException

        raise AppException("Session not found", code=404401, status_code=404)

    settings = get_settings()
    recent = await session_store.get_recent_messages(
        db,
        session_id=payload.session_id,
        limit=settings.recent_message_limit,
    )
    policy_decision = context_policy.decide(payload.query, default_top_k=payload.top_k)
    memory_types = payload.memory_types or policy_decision.memory_types
    memories = (
        await memory_retriever.search_memories(
            db,
            user_id=current_user.id,
            query=policy_decision.memory_query,
            memory_types=memory_types,
            top_k=policy_decision.memory_top_k,
        )
        if settings.memory_enabled
        else []
    )
    task_state = await task_manager.get_active_task_by_session(
        db,
        session_id=payload.session_id,
        user_id=current_user.id,
    )
    assembled = context_assembler.assemble(
        RequestContext(
            user_id=current_user.id,
            session_id=payload.session_id,
            query=payload.query,
            system_prompt=payload.system_prompt,
            recent_messages=[chat_message_to_context_message(item) for item in recent],
            session_summary=session.summary,
            task_state=task_state,
            retrieved_memories=memories,
            available_tools=[{"name": "knowledge_retrieve", "description": "Search enterprise knowledge bases."}],
            context_policy=policy_decision,
        )
    )
    await db.commit()
    return success_response(assembled.model_dump(), request_id=getattr(request.state, "request_id", None))
