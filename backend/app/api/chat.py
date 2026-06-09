import asyncio
import json
import logging
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy import delete, select
from sse_starlette.sse import EventSourceResponse

from backend.app.core.database import AsyncSessionLocal
from backend.app.core.deps import DbSession, require_permission
from backend.app.core.exceptions import AppException
from backend.app.models import Agent, ChatMessage, ChatSession, User
from backend.app.schemas.chat import (
    AgentItem,
    ChatMessageItem,
    ChatSessionCreateRequest,
    ChatSessionDetail,
    ChatSessionItem,
    ChatStreamRequest,
)
from backend.app.schemas.response import ApiResponse, success_response
from backend.app.services.agent_runtime import DEFAULT_AGENT_CODE, agent_runtime_service

router = APIRouter(prefix="/chat", tags=["Chat"])
CanUseChat = Annotated[User, Depends(require_permission("chat:use"))]
logger = logging.getLogger("backend.chat")
STREAM_HEARTBEAT_SECONDS = 10


def to_agent_item(agent: Agent) -> AgentItem:
    return AgentItem(
        id=agent.id,
        code=agent.code,
        name=agent.name,
        description=agent.description,
        status=agent.status,
    )


def to_session_item(session: ChatSession) -> ChatSessionItem:
    return ChatSessionItem(
        id=session.id,
        agent_id=session.agent_id,
        title=session.title,
        summary=session.summary,
        created_at=session.created_at,
        updated_at=session.updated_at,
    )


def to_message_item(message: ChatMessage) -> ChatMessageItem:
    return ChatMessageItem(
        id=message.id,
        session_id=message.session_id,
        role=message.role,
        content=message.content,
        message_metadata=message.message_metadata,
        created_at=message.created_at,
    )


def build_stream_payload(event_type: str, data) -> str:
    """Serialize a chat stream payload consistently for the frontend."""
    return json.dumps({"type": event_type, "data": data}, ensure_ascii=False)


def build_stream_error_payload(exc: Exception, *, request_id: str | None = None) -> str:
    """Serialize stream errors with code/message/request_id fields."""
    if isinstance(exc, AppException):
        code = exc.code
        message = exc.message
    else:
        code = 500000
        message = str(exc)
    return build_stream_payload("error", {"code": code, "message": message, "request_id": request_id})


async def get_default_agent(db: DbSession) -> Agent:
    result = await db.execute(select(Agent).where(Agent.code == DEFAULT_AGENT_CODE))
    agent = result.scalar_one_or_none()
    if agent is None:
        raise AppException("默认知识问答 Agent 不存在", code=404501, status_code=404)
    return agent


async def get_agent_or_404(db: DbSession, agent_id: str) -> Agent:
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    if agent is None or agent.status != "enabled":
        raise AppException("Agent 不存在或未启用", code=404501, status_code=404)
    return agent


async def get_user_session_or_404(db: DbSession, session_id: str, user_id: str) -> ChatSession:
    result = await db.execute(
        select(ChatSession).where(
            ChatSession.id == session_id,
            ChatSession.user_id == user_id,
        )
    )
    session = result.scalar_one_or_none()
    if session is None:
        raise AppException("会话不存在", code=404401, status_code=404)
    return session


@router.get("/agents", response_model=ApiResponse[list[AgentItem]])
async def list_chat_agents(request: Request, db: DbSession, _: CanUseChat) -> dict:
    result = await db.execute(select(Agent).where(Agent.status == "enabled").order_by(Agent.created_at.asc()))
    items = [to_agent_item(agent).model_dump() for agent in result.scalars().all()]
    return success_response(items, request_id=getattr(request.state, "request_id", None))


@router.get("/sessions", response_model=ApiResponse[list[ChatSessionItem]])
async def list_chat_sessions(request: Request, db: DbSession, current_user: CanUseChat) -> dict:
    result = await db.execute(
        select(ChatSession)
        .where(ChatSession.user_id == current_user.id)
        .order_by(ChatSession.updated_at.desc())
    )
    items = [to_session_item(session).model_dump() for session in result.scalars().all()]
    return success_response(items, request_id=getattr(request.state, "request_id", None))


@router.post("/sessions", response_model=ApiResponse[ChatSessionItem])
async def create_chat_session(
    payload: ChatSessionCreateRequest,
    request: Request,
    db: DbSession,
    current_user: CanUseChat,
) -> dict:
    agent = await get_agent_or_404(db, payload.agent_id) if payload.agent_id else await get_default_agent(db)
    session = ChatSession(
        user_id=current_user.id,
        agent_id=agent.id,
        title=payload.title or "新会话",
    )
    db.add(session)
    await db.commit()
    return success_response(
        to_session_item(session).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/sessions/{session_id}", response_model=ApiResponse[ChatSessionDetail])
async def get_chat_session(
    session_id: str,
    request: Request,
    db: DbSession,
    current_user: CanUseChat,
) -> dict:
    session = await get_user_session_or_404(db, session_id, current_user.id)
    result = await db.execute(
        select(ChatMessage)
        .where(ChatMessage.session_id == session.id)
        .order_by(ChatMessage.created_at.asc())
    )
    detail = ChatSessionDetail(
        **to_session_item(session).model_dump(),
        messages=[to_message_item(message) for message in result.scalars().all()],
    )
    return success_response(
        detail.model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.delete("/sessions/{session_id}", response_model=ApiResponse[dict[str, str]])
async def delete_chat_session(
    session_id: str,
    request: Request,
    db: DbSession,
    current_user: CanUseChat,
) -> dict:
    session = await get_user_session_or_404(db, session_id, current_user.id)
    await db.execute(delete(ChatMessage).where(ChatMessage.session_id == session.id))
    await db.execute(delete(ChatSession).where(ChatSession.id == session.id))
    await db.commit()
    return success_response({"status": "ok"}, request_id=getattr(request.state, "request_id", None))


@router.post("/sessions/{session_id}/messages/stream")
async def stream_chat_message(
    session_id: str,
    payload: ChatStreamRequest,
    request: Request,
    current_user: CanUseChat,
) -> EventSourceResponse:
    logger.info(
        "chat stream accepted session_id=%s user_id=%s content_length=%s kb_count=%s",
        session_id,
        current_user.id,
        len(payload.content),
        len(payload.knowledge_base_ids),
    )

    async def event_generator():
        logger.info("chat stream generator started session_id=%s user_id=%s", session_id, current_user.id)
        request_id = getattr(request.state, "request_id", None)
        async with AsyncSessionLocal() as db:
            stream = None
            try:
                stream = agent_runtime_service.stream_chat(
                    db,
                    session_id=session_id,
                    current_user=current_user,
                    content=payload.content,
                    knowledge_base_ids=payload.knowledge_base_ids,
                    top_k=payload.top_k,
                )
                next_event_task = asyncio.create_task(anext(stream))
                while True:
                    try:
                        done, _ = await asyncio.wait({next_event_task}, timeout=STREAM_HEARTBEAT_SECONDS)
                        if not done:
                            yield {
                                "event": "heartbeat",
                                "data": build_stream_payload(
                                    "heartbeat",
                                    {"timestamp": datetime.now(UTC).isoformat(), "request_id": request_id},
                                ),
                            }
                            continue
                        event = next_event_task.result()
                    except StopAsyncIteration:
                        break
                    except asyncio.CancelledError:
                        if not next_event_task.done():
                            next_event_task.cancel()
                        raise
                    else:
                        next_event_task = asyncio.create_task(anext(stream))
                        yield {
                            "event": "message",
                            "data": json.dumps(event, ensure_ascii=False),
                        }
                logger.info("chat stream generator completed session_id=%s user_id=%s", session_id, current_user.id)
            except Exception as exc:
                await db.rollback()
                message = exc.message if isinstance(exc, AppException) else str(exc)
                logger.exception(
                    "chat stream failed session_id=%s user_id=%s error=%s",
                    session_id,
                    current_user.id,
                    message,
                )
                yield {
                    "event": "error",
                    "data": build_stream_error_payload(exc, request_id=request_id),
                }
            finally:
                if stream is not None:
                    await stream.aclose()

    return EventSourceResponse(
        event_generator(),
        ping=15,
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
