from typing import Annotated
from uuid import uuid4
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query, Request

from backend.app.core.deps import DbSession, require_permission
from backend.app.core.exceptions import AppException
from backend.app.memory.retriever import memory_retriever
from backend.app.memory.schemas import MemoryCreateRequest, MemoryItem, MemorySearchResult, MemoryUpdateRequest
from backend.app.memory.store import memory_store
from backend.app.models import User
from backend.app.schemas.response import ApiResponse, success_response


router = APIRouter(prefix="/memory", tags=["Memory"])
CanUseMemory = Annotated[User, Depends(require_permission("chat:use"))]


def utc_now() -> datetime:
    return datetime.now(UTC)


@router.post("", response_model=ApiResponse[MemoryItem])
async def create_memory(
    payload: MemoryCreateRequest,
    request: Request,
    db: DbSession,
    current_user: CanUseMemory,
) -> dict:
    now = utc_now()
    memory = MemoryItem(
        memory_id=str(uuid4()),
        user_id=current_user.id,
        session_id=payload.session_id,
        scope=payload.scope,
        memory_type=payload.memory_type,
        content=payload.content,
        summary=payload.summary,
        metadata=payload.metadata,
        source=payload.source,
        confidence=payload.confidence,
        importance=payload.importance,
        status=payload.status,
        reason=payload.reason,
        needs_confirmation=payload.needs_confirmation,
        access_count=0,
        created_at=now,
        updated_at=now,
        expires_at=payload.expires_at,
    )
    stored = await memory_store.create_memory(db, memory)
    await db.commit()
    return success_response(stored.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.get("", response_model=ApiResponse[list[MemoryItem]])
async def list_memories(
    request: Request,
    db: DbSession,
    current_user: CanUseMemory,
    memory_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict:
    memories = await memory_store.list_memories(db, user_id=current_user.id, memory_type=memory_type, status=status)
    return success_response([item.model_dump() for item in memories], request_id=getattr(request.state, "request_id", None))


@router.get("/search", response_model=ApiResponse[list[MemorySearchResult]])
async def search_memories(
    request: Request,
    db: DbSession,
    current_user: CanUseMemory,
    query: str = Query(min_length=1),
    memory_types: list[str] | None = Query(default=None),
    top_k: int = Query(default=5, ge=1, le=20),
) -> dict:
    memories = await memory_retriever.search_memories(
        db,
        user_id=current_user.id,
        query=query,
        memory_types=memory_types,
        top_k=top_k,
    )
    await db.commit()
    return success_response([item.model_dump() for item in memories], request_id=getattr(request.state, "request_id", None))


@router.patch("/{memory_id}", response_model=ApiResponse[MemoryItem])
async def update_memory(
    memory_id: str,
    payload: MemoryUpdateRequest,
    request: Request,
    db: DbSession,
    current_user: CanUseMemory,
) -> dict:
    updated = await memory_store.update_memory(
        db,
        memory_id,
        payload.model_dump(exclude_unset=True),
        user_id=current_user.id,
    )
    if updated is None:
        raise AppException("Memory not found", code=404901, status_code=404)
    await db.commit()
    return success_response(updated.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.delete("/{memory_id}", response_model=ApiResponse[dict[str, str]])
async def delete_memory(
    memory_id: str,
    request: Request,
    db: DbSession,
    current_user: CanUseMemory,
) -> dict:
    deleted = await memory_store.delete_memory(db, memory_id, user_id=current_user.id)
    if not deleted:
        raise AppException("Memory not found", code=404901, status_code=404)
    await db.commit()
    return success_response({"status": "ok"}, request_id=getattr(request.state, "request_id", None))
