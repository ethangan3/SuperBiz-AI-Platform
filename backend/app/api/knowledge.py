from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4
from pathlib import Path

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from sqlalchemy import delete, func, select

from backend.app.core.deps import DbSession, require_permission
from backend.app.core.exceptions import AppException
from backend.app.models import (
    Document,
    DocumentChunk,
    KnowledgeBase,
    KnowledgeBasePermission,
    RagEvalCase,
    RagEvalResult,
    RagEvalRun,
    RagEvalSet,
    Task,
    User,
)
from backend.app.schemas.knowledge import (
    DocumentBatchUploadItem,
    DocumentBatchUploadResult,
    DocumentItem,
    DocumentUploadResult,
    KnowledgeBaseCreateRequest,
    KnowledgeBaseItem,
    KnowledgeBasePermissionItem,
    KnowledgeBasePermissionsUpdateRequest,
    KnowledgeBaseUpdateRequest,
    RagEvalCaseCreateRequest,
    RagEvalCaseItem,
    RagEvalRunCreateRequest,
    RagEvalRunItem,
    RagEvalResultItem,
    RagEvalSetCreateRequest,
    RagEvalSetItem,
    RetrievalResultItem,
    RetrievalConfigItem,
    RetrievalConfigUpdateRequest,
    RetrievalTestRequest,
    TaskItem,
)
from backend.app.schemas.pagination import PageResponse, build_page_response, normalize_pagination, page_offset
from backend.app.schemas.response import ApiResponse, success_response
from backend.app.services.audit import write_audit_log
from backend.app.services.file_storage import sanitize_filename, save_document_upload
from backend.app.services.knowledge_acl import (
    ensure_can_manage_knowledge_base_permissions,
    ensure_can_edit_knowledge_base,
    ensure_can_view_knowledge_base,
    get_accessible_knowledge_base_ids,
    get_effective_knowledge_base_access,
)
from backend.app.services.task_events import write_task_event
from backend.app.services.task_queue import enqueue_document_index, enqueue_rag_evaluation
from backend.app.services.vector_store import delete_document_vectors, search_knowledge_base

router = APIRouter(prefix="/knowledge-bases", tags=["Knowledge"])
CanViewKnowledge = Annotated[User, Depends(require_permission("knowledge:view"))]
CanManageKnowledge = Annotated[User, Depends(require_permission("knowledge:manage"))]


def utc_now() -> datetime:
    return datetime.now(UTC)


def normalize_source_key(file_name: str) -> str:
    return sanitize_filename(file_name).lower()


async def enqueue_index_task(db: DbSession, *, task: Task, document: Document) -> None:
    try:
        job_id = await enqueue_document_index(document.id, task.id)
    except Exception as exc:
        task.status = "failed"
        task.progress = 100
        task.error_message = f"索引任务入队失败: {exc}"
        task.completed_at = utc_now()
        document.index_status = "failed"
        await write_task_event(
            db,
            source="task",
            task_id=task.id,
            event_type="enqueue_failed",
            level="error",
            title="文档索引任务入队失败",
            message=str(exc),
        )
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
        title="文档索引任务已入队",
        detail={"worker_job_id": job_id, "document_id": document.id},
    )
    await db.commit()


async def get_knowledge_base_or_404(db: DbSession, knowledge_base_id: str) -> KnowledgeBase:
    result = await db.execute(select(KnowledgeBase).where(KnowledgeBase.id == knowledge_base_id))
    knowledge_base = result.scalar_one_or_none()

    if knowledge_base is None:
        raise AppException("知识库不存在", code=404301, status_code=404)

    return knowledge_base


async def get_document_or_404(
    db: DbSession,
    *,
    knowledge_base_id: str,
    document_id: str,
) -> Document:
    result = await db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.knowledge_base_id == knowledge_base_id,
        )
    )
    document = result.scalar_one_or_none()

    if document is None:
        raise AppException("文档不存在", code=404302, status_code=404)

    return document


def delete_local_file(file_path: str) -> None:
    try:
        Path(file_path).unlink(missing_ok=True)
    except OSError:
        pass


async def count_documents(db: DbSession, knowledge_base_id: str) -> int:
    result = await db.execute(
        select(func.count(Document.id)).where(
            Document.knowledge_base_id == knowledge_base_id,
            Document.is_latest.is_(True),
        )
    )
    return int(result.scalar_one())


async def count_chunks(db: DbSession, document_id: str) -> int:
    result = await db.execute(
        select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == document_id)
    )
    return int(result.scalar_one())


async def to_knowledge_base_item(
    db: DbSession,
    knowledge_base: KnowledgeBase,
    current_user: User,
) -> KnowledgeBaseItem:
    current_access_level = await get_effective_knowledge_base_access(db, current_user, knowledge_base)
    can_edit = current_access_level in {"editor", "owner"}
    return KnowledgeBaseItem(
        id=knowledge_base.id,
        name=knowledge_base.name,
        description=knowledge_base.description,
        visibility=knowledge_base.visibility,
        owner_id=knowledge_base.owner_id,
        current_access_level=current_access_level,
        can_view=current_access_level is not None,
        can_edit=can_edit,
        can_manage_permissions=current_access_level == "owner",
        document_count=await count_documents(db, knowledge_base.id),
        top_k=knowledge_base.top_k,
        chunk_size=knowledge_base.chunk_size,
        chunk_overlap=knowledge_base.chunk_overlap,
        reranker_enabled=knowledge_base.reranker_enabled,
        reranker_provider=knowledge_base.reranker_provider,
        embedding_provider=knowledge_base.embedding_provider,
        embedding_model=knowledge_base.embedding_model,
        created_at=knowledge_base.created_at,
        updated_at=knowledge_base.updated_at,
    )


async def to_document_item(db: DbSession, document: Document) -> DocumentItem:
    return DocumentItem(
        id=document.id,
        knowledge_base_id=document.knowledge_base_id,
        file_name=document.file_name,
        file_type=document.file_type,
        file_size=document.file_size,
        source_key=document.source_key,
        version=document.version,
        is_latest=document.is_latest,
        version_note=document.version_note,
        supersedes_document_id=document.supersedes_document_id,
        parse_status=document.parse_status,
        index_status=document.index_status,
        chunk_count=await count_chunks(db, document.id),
        uploaded_by=document.uploaded_by,
        created_at=document.created_at,
        updated_at=document.updated_at,
    )


def to_task_item(task: Task) -> TaskItem:
    return TaskItem(
        id=task.id,
        task_type=task.task_type,
        status=task.status,
        progress=task.progress,
        title=task.title,
        result=task.result,
        error_message=task.error_message,
        worker_job_id=task.worker_job_id,
        created_at=task.created_at,
        queued_at=task.queued_at,
        started_at=task.started_at,
        completed_at=task.completed_at,
        cancel_requested_at=task.cancel_requested_at,
    )


def to_permission_item(permission: KnowledgeBasePermission) -> KnowledgeBasePermissionItem:
    return KnowledgeBasePermissionItem(
        id=permission.id,
        knowledge_base_id=permission.knowledge_base_id,
        subject_type=permission.subject_type,
        subject_id=permission.subject_id,
        access_level=permission.access_level,
        created_at=permission.created_at,
        updated_at=permission.updated_at,
    )


def to_retrieval_config_item(knowledge_base: KnowledgeBase) -> RetrievalConfigItem:
    return RetrievalConfigItem(
        top_k=knowledge_base.top_k,
        chunk_size=knowledge_base.chunk_size,
        chunk_overlap=knowledge_base.chunk_overlap,
        reranker_enabled=knowledge_base.reranker_enabled,
        reranker_provider=knowledge_base.reranker_provider,
        embedding_provider=knowledge_base.embedding_provider,
        embedding_model=knowledge_base.embedding_model,
    )


async def count_eval_cases(db: DbSession, eval_set_id: str) -> int:
    result = await db.execute(select(func.count(RagEvalCase.id)).where(RagEvalCase.eval_set_id == eval_set_id))
    return int(result.scalar_one())


async def to_eval_set_item(db: DbSession, eval_set: RagEvalSet) -> RagEvalSetItem:
    return RagEvalSetItem(
        id=eval_set.id,
        knowledge_base_id=eval_set.knowledge_base_id,
        name=eval_set.name,
        description=eval_set.description,
        case_count=await count_eval_cases(db, eval_set.id),
        created_by=eval_set.created_by,
        created_at=eval_set.created_at,
        updated_at=eval_set.updated_at,
    )


def to_eval_case_item(eval_case: RagEvalCase) -> RagEvalCaseItem:
    return RagEvalCaseItem(
        id=eval_case.id,
        eval_set_id=eval_case.eval_set_id,
        question=eval_case.question,
        expected_answer=eval_case.expected_answer,
        expected_sources=eval_case.expected_sources,
        should_answer=eval_case.should_answer,
        tags=eval_case.tags,
        created_at=eval_case.created_at,
        updated_at=eval_case.updated_at,
    )


def to_eval_result_item(result: RagEvalResult) -> RagEvalResultItem:
    return RagEvalResultItem(
        id=result.id,
        run_id=result.run_id,
        case_id=result.case_id,
        question=result.question,
        retrieved_sources=result.retrieved_sources,
        answer=result.answer,
        metrics=result.metrics,
        passed=result.passed,
        created_at=result.created_at,
    )


async def to_eval_run_item(db: DbSession, run: RagEvalRun, *, include_results: bool = False) -> RagEvalRunItem:
    results: list[RagEvalResultItem] = []
    if include_results:
        result_rows = await db.execute(
            select(RagEvalResult).where(RagEvalResult.run_id == run.id).order_by(RagEvalResult.created_at.asc())
        )
        results = [to_eval_result_item(item) for item in result_rows.scalars().all()]

    return RagEvalRunItem(
        id=run.id,
        eval_set_id=run.eval_set_id,
        knowledge_base_id=run.knowledge_base_id,
        task_id=run.task_id,
        status=run.status,
        metrics=run.metrics,
        created_by=run.created_by,
        created_at=run.created_at,
        completed_at=run.completed_at,
        results=results,
    )


@router.get("", response_model=ApiResponse[list[KnowledgeBaseItem]])
async def list_knowledge_bases(request: Request, db: DbSession, current_user: CanViewKnowledge) -> dict:
    statement = select(KnowledgeBase).order_by(KnowledgeBase.updated_at.desc())
    accessible_ids = await get_accessible_knowledge_base_ids(db, current_user)
    if accessible_ids is not None:
        if not accessible_ids:
            return success_response([], request_id=getattr(request.state, "request_id", None))
        statement = statement.where(KnowledgeBase.id.in_(accessible_ids))
    result = await db.execute(statement)
    items = [
        (await to_knowledge_base_item(db, knowledge_base, current_user)).model_dump()
        for knowledge_base in result.scalars().all()
    ]
    return success_response(items, request_id=getattr(request.state, "request_id", None))


@router.post("", response_model=ApiResponse[KnowledgeBaseItem])
async def create_knowledge_base(
    payload: KnowledgeBaseCreateRequest,
    request: Request,
    db: DbSession,
    current_user: CanManageKnowledge,
) -> dict:
    knowledge_base = KnowledgeBase(
        name=payload.name,
        description=payload.description,
        visibility=payload.visibility,
        owner_id=current_user.id,
    )
    db.add(knowledge_base)
    await db.flush()
    db.add(
        KnowledgeBasePermission(
            knowledge_base_id=knowledge_base.id,
            subject_type="user",
            subject_id=current_user.id,
            access_level="owner",
        )
    )
    await write_audit_log(
        db,
        action="knowledge.create",
        resource_type="knowledge_base",
        resource_id=knowledge_base.id,
        user_id=current_user.id,
        detail={"name": knowledge_base.name, "visibility": knowledge_base.visibility},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response(
        (await to_knowledge_base_item(db, knowledge_base, current_user)).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/{knowledge_base_id}", response_model=ApiResponse[KnowledgeBaseItem])
async def get_knowledge_base(
    knowledge_base_id: str,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
) -> dict:
    knowledge_base = await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_view_knowledge_base(db, current_user, knowledge_base.id)
    return success_response(
        (await to_knowledge_base_item(db, knowledge_base, current_user)).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.patch("/{knowledge_base_id}", response_model=ApiResponse[KnowledgeBaseItem])
async def update_knowledge_base(
    knowledge_base_id: str,
    payload: KnowledgeBaseUpdateRequest,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
) -> dict:
    knowledge_base = await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_edit_knowledge_base(db, current_user, knowledge_base)
    update_data = payload.model_dump(exclude_unset=True)

    if "name" in update_data and payload.name is not None:
        knowledge_base.name = payload.name
    if "description" in update_data:
        knowledge_base.description = payload.description
    if "visibility" in update_data and payload.visibility is not None:
        knowledge_base.visibility = payload.visibility

    await write_audit_log(
        db,
        action="knowledge.update",
        resource_type="knowledge_base",
        resource_id=knowledge_base.id,
        user_id=current_user.id,
        detail=update_data,
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response(
        (await to_knowledge_base_item(db, knowledge_base, current_user)).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.delete("/{knowledge_base_id}", response_model=ApiResponse[dict[str, str]])
async def delete_knowledge_base(
    knowledge_base_id: str,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
) -> dict:
    knowledge_base = await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_manage_knowledge_base_permissions(db, current_user, knowledge_base)
    document_result = await db.execute(
        select(Document.id).where(Document.knowledge_base_id == knowledge_base_id)
    )
    document_ids = list(document_result.scalars().all())

    for document_id in document_ids:
        delete_document_vectors(document_id)

    if document_ids:
        await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id.in_(document_ids)))

    await db.execute(delete(Document).where(Document.knowledge_base_id == knowledge_base_id))
    await db.execute(delete(KnowledgeBase).where(KnowledgeBase.id == knowledge_base_id))
    await write_audit_log(
        db,
        action="knowledge.delete",
        resource_type="knowledge_base",
        resource_id=knowledge_base_id,
        user_id=current_user.id,
        detail={"name": knowledge_base.name},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response({"status": "ok"}, request_id=getattr(request.state, "request_id", None))


def apply_document_filters(
    statement,
    *,
    knowledge_base_id: str,
    file_name: str | None = None,
    index_status: str | None = None,
):
    statement = statement.where(Document.knowledge_base_id == knowledge_base_id, Document.is_latest.is_(True))
    if file_name:
        statement = statement.where(Document.file_name.ilike(f"%{file_name}%"))
    if index_status:
        statement = statement.where(Document.index_status == index_status)
    return statement


@router.get("/{knowledge_base_id}/documents", response_model=ApiResponse[list[DocumentItem] | PageResponse[DocumentItem]])
async def list_documents(
    knowledge_base_id: str,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
    limit: int = Query(default=500, ge=1, le=500),
    paged: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    file_name: str | None = Query(default=None),
    index_status: str | None = Query(default=None),
) -> dict:
    await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_view_knowledge_base(db, current_user, knowledge_base_id)
    if paged:
        normalized_page, normalized_size = normalize_pagination(page, page_size)
        count_statement = apply_document_filters(
            select(func.count(Document.id)),
            knowledge_base_id=knowledge_base_id,
            file_name=file_name,
            index_status=index_status,
        )
        total_result = await db.execute(count_statement)
        total = int(total_result.scalar_one())
        statement = apply_document_filters(
            select(Document).order_by(Document.created_at.desc()),
            knowledge_base_id=knowledge_base_id,
            file_name=file_name,
            index_status=index_status,
        ).offset(page_offset(normalized_page, normalized_size)).limit(normalized_size)
        result = await db.execute(statement)
        documents = [(await to_document_item(db, document)).model_dump() for document in result.scalars().all()]
        data = build_page_response(documents, total=total, page=normalized_page, page_size=normalized_size)
        return success_response(data.model_dump(), request_id=getattr(request.state, "request_id", None))

    result = await db.execute(
        apply_document_filters(
            select(Document).order_by(Document.created_at.desc()).limit(limit),
            knowledge_base_id=knowledge_base_id,
            file_name=file_name,
            index_status=index_status,
        )
    )
    documents = [(await to_document_item(db, document)).model_dump() for document in result.scalars().all()]
    return success_response(documents, request_id=getattr(request.state, "request_id", None))


@router.delete(
    "/{knowledge_base_id}/documents/{document_id}",
    response_model=ApiResponse[dict[str, str]],
)
async def delete_document(
    knowledge_base_id: str,
    document_id: str,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
) -> dict:
    knowledge_base = await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_edit_knowledge_base(db, current_user, knowledge_base)
    document = await get_document_or_404(
        db,
        knowledge_base_id=knowledge_base_id,
        document_id=document_id,
    )
    file_path = document.file_path
    source_key = document.source_key
    was_latest = document.is_latest

    delete_document_vectors(document.id)
    await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
    await db.execute(delete(Document).where(Document.id == document.id))
    if was_latest:
        previous_result = await db.execute(
            select(Document)
            .where(Document.knowledge_base_id == knowledge_base_id, Document.source_key == source_key)
            .order_by(Document.version.desc())
            .limit(1)
        )
        previous_document = previous_result.scalar_one_or_none()
        if previous_document is not None:
            previous_document.is_latest = True
    await write_audit_log(
        db,
        action="knowledge.document_delete",
        resource_type="document",
        resource_id=document.id,
        user_id=current_user.id,
        detail={"file_name": document.file_name, "knowledge_base_id": knowledge_base_id},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    delete_local_file(file_path)
    return success_response({"status": "ok"}, request_id=getattr(request.state, "request_id", None))


@router.post(
    "/{knowledge_base_id}/documents/{document_id}/reindex",
    response_model=ApiResponse[DocumentUploadResult],
)
async def reindex_document(
    knowledge_base_id: str,
    document_id: str,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
) -> dict:
    knowledge_base = await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_edit_knowledge_base(db, current_user, knowledge_base)
    document = await get_document_or_404(
        db,
        knowledge_base_id=knowledge_base_id,
        document_id=document_id,
    )
    document.index_status = "pending"
    task = Task(
        task_type="document_index",
        status="pending",
        progress=0,
        title=f"重新索引文档: {document.file_name}",
        payload={"document_id": document.id, "knowledge_base_id": knowledge_base_id},
        created_by=current_user.id,
    )
    db.add(task)
    await db.flush()
    await write_audit_log(
        db,
        action="knowledge.document_reindex",
        resource_type="document",
        resource_id=document.id,
        user_id=current_user.id,
        detail={"file_name": document.file_name, "knowledge_base_id": knowledge_base_id},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    await enqueue_index_task(db, task=task, document=document)
    data = DocumentUploadResult(
        document=await to_document_item(db, document),
        task=to_task_item(task),
    )
    return success_response(data.model_dump(), request_id=getattr(request.state, "request_id", None))


async def create_document_upload_result(
    db: DbSession,
    *,
    knowledge_base_id: str,
    current_user: User,
    request: Request,
    file: UploadFile,
    version_note: str | None = None,
    source_key_override: str | None = None,
) -> DocumentUploadResult:
    document_id = str(uuid4())
    stored_file = await save_document_upload(
        knowledge_base_id=knowledge_base_id,
        document_id=document_id,
        upload_file=file,
    )
    source_key = source_key_override or normalize_source_key(stored_file.file_name)
    latest_result = await db.execute(
        select(Document)
        .where(Document.knowledge_base_id == knowledge_base_id, Document.source_key == source_key)
        .order_by(Document.version.desc())
        .limit(1)
    )
    latest_document = latest_result.scalar_one_or_none()
    version = (latest_document.version + 1) if latest_document else 1
    if latest_document is not None:
        latest_document.is_latest = False

    document = Document(
        id=document_id,
        knowledge_base_id=knowledge_base_id,
        file_name=stored_file.file_name,
        file_path=stored_file.file_path,
        file_type=stored_file.file_type,
        file_size=stored_file.file_size,
        source_key=source_key,
        version=version,
        is_latest=True,
        version_note=version_note,
        supersedes_document_id=latest_document.id if latest_document else None,
        parse_status="uploaded",
        index_status="pending",
        uploaded_by=current_user.id,
    )
    task = Task(
        task_type="document_index",
        status="pending",
        progress=0,
        title=f"索引文档: {stored_file.file_name}",
        payload={"document_id": document.id, "knowledge_base_id": knowledge_base_id, "version": version},
        created_by=current_user.id,
    )
    db.add(document)
    db.add(task)
    await db.flush()
    await write_audit_log(
        db,
        action="knowledge.document_upload",
        resource_type="document",
        resource_id=document.id,
        user_id=current_user.id,
        detail={
            "file_name": document.file_name,
            "knowledge_base_id": knowledge_base_id,
            "source_key": source_key,
            "version": version,
            "index_status": "pending",
        },
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    await enqueue_index_task(db, task=task, document=document)
    return DocumentUploadResult(
        document=await to_document_item(db, document),
        task=to_task_item(task),
    )


@router.post("/{knowledge_base_id}/documents", response_model=ApiResponse[DocumentUploadResult])
async def upload_document(
    knowledge_base_id: str,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
    file: UploadFile = File(...),
) -> dict:
    knowledge_base = await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_edit_knowledge_base(db, current_user, knowledge_base)
    data = await create_document_upload_result(
        db,
        knowledge_base_id=knowledge_base_id,
        current_user=current_user,
        request=request,
        file=file,
    )
    return success_response(data.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.post("/{knowledge_base_id}/documents/batch", response_model=ApiResponse[DocumentBatchUploadResult])
async def upload_documents_batch(
    knowledge_base_id: str,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
    files: list[UploadFile] = File(...),
) -> dict:
    knowledge_base = await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_edit_knowledge_base(db, current_user, knowledge_base)
    items: list[DocumentBatchUploadItem] = []
    for file in files:
        file_name = file.filename or "document"
        try:
            result = await create_document_upload_result(
                db,
                knowledge_base_id=knowledge_base_id,
                current_user=current_user,
                request=request,
                file=file,
            )
            items.append(
                DocumentBatchUploadItem(
                    file_name=file_name,
                    document=result.document,
                    task=result.task,
                )
            )
        except Exception as exc:
            await db.rollback()
            items.append(DocumentBatchUploadItem(file_name=file_name, error=str(exc)))
    return success_response(
        DocumentBatchUploadResult(items=items).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.get(
    "/{knowledge_base_id}/documents/{document_id}/versions",
    response_model=ApiResponse[list[DocumentItem]],
)
async def list_document_versions(
    knowledge_base_id: str,
    document_id: str,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
) -> dict:
    await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_view_knowledge_base(db, current_user, knowledge_base_id)
    document = await get_document_or_404(db, knowledge_base_id=knowledge_base_id, document_id=document_id)
    result = await db.execute(
        select(Document)
        .where(Document.knowledge_base_id == knowledge_base_id, Document.source_key == document.source_key)
        .order_by(Document.version.desc())
    )
    versions = [(await to_document_item(db, item)).model_dump() for item in result.scalars().all()]
    return success_response(versions, request_id=getattr(request.state, "request_id", None))


@router.post(
    "/{knowledge_base_id}/documents/{document_id}/versions",
    response_model=ApiResponse[DocumentUploadResult],
)
async def upload_document_version(
    knowledge_base_id: str,
    document_id: str,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
    file: UploadFile = File(...),
) -> dict:
    knowledge_base = await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_edit_knowledge_base(db, current_user, knowledge_base)
    base_document = await get_document_or_404(db, knowledge_base_id=knowledge_base_id, document_id=document_id)
    result = await create_document_upload_result(
        db,
        knowledge_base_id=knowledge_base_id,
        current_user=current_user,
        request=request,
        file=file,
        version_note=f"new version for {base_document.source_key}",
        source_key_override=base_document.source_key,
    )
    return success_response(result.model_dump(), request_id=getattr(request.state, "request_id", None))


@router.post(
    "/{knowledge_base_id}/documents/{document_id}/activate",
    response_model=ApiResponse[DocumentItem],
)
async def activate_document_version(
    knowledge_base_id: str,
    document_id: str,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
) -> dict:
    knowledge_base = await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_edit_knowledge_base(db, current_user, knowledge_base)
    document = await get_document_or_404(db, knowledge_base_id=knowledge_base_id, document_id=document_id)
    result = await db.execute(
        select(Document).where(Document.knowledge_base_id == knowledge_base_id, Document.source_key == document.source_key)
    )
    for item in result.scalars().all():
        item.is_latest = item.id == document.id
    await write_audit_log(
        db,
        action="knowledge.document_activate",
        resource_type="document",
        resource_id=document.id,
        user_id=current_user.id,
        detail={"knowledge_base_id": knowledge_base_id, "source_key": document.source_key, "version": document.version},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response(
        (await to_document_item(db, document)).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/{knowledge_base_id}/permissions", response_model=ApiResponse[list[KnowledgeBasePermissionItem]])
async def list_knowledge_base_permissions(
    knowledge_base_id: str,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
) -> dict:
    knowledge_base = await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_manage_knowledge_base_permissions(db, current_user, knowledge_base)
    result = await db.execute(
        select(KnowledgeBasePermission)
        .where(KnowledgeBasePermission.knowledge_base_id == knowledge_base_id)
        .order_by(KnowledgeBasePermission.subject_type, KnowledgeBasePermission.subject_id)
    )
    data = [to_permission_item(item).model_dump() for item in result.scalars().all()]
    return success_response(data, request_id=getattr(request.state, "request_id", None))


@router.put("/{knowledge_base_id}/permissions", response_model=ApiResponse[list[KnowledgeBasePermissionItem]])
async def update_knowledge_base_permissions(
    knowledge_base_id: str,
    payload: KnowledgeBasePermissionsUpdateRequest,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
) -> dict:
    knowledge_base = await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_manage_knowledge_base_permissions(db, current_user, knowledge_base)
    permissions = payload.permissions
    owner_count = sum(1 for item in permissions if item.access_level == "owner")
    if owner_count == 0:
        raise AppException("至少保留一个 owner 权限", code=400305, status_code=400)
    await db.execute(delete(KnowledgeBasePermission).where(KnowledgeBasePermission.knowledge_base_id == knowledge_base_id))
    for item in permissions:
        db.add(
            KnowledgeBasePermission(
                knowledge_base_id=knowledge_base_id,
                subject_type=item.subject_type,
                subject_id=item.subject_id,
                access_level=item.access_level,
            )
        )
    await write_audit_log(
        db,
        action="knowledge.permissions_update",
        resource_type="knowledge_base",
        resource_id=knowledge_base_id,
        user_id=current_user.id,
        detail=payload.model_dump(),
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    result = await db.execute(
        select(KnowledgeBasePermission)
        .where(KnowledgeBasePermission.knowledge_base_id == knowledge_base_id)
        .order_by(KnowledgeBasePermission.subject_type, KnowledgeBasePermission.subject_id)
    )
    data = [to_permission_item(item).model_dump() for item in result.scalars().all()]
    return success_response(data, request_id=getattr(request.state, "request_id", None))


@router.get("/{knowledge_base_id}/retrieval-config", response_model=ApiResponse[RetrievalConfigItem])
async def get_retrieval_config(
    knowledge_base_id: str,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
) -> dict:
    knowledge_base = await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_view_knowledge_base(db, current_user, knowledge_base_id)
    return success_response(
        to_retrieval_config_item(knowledge_base).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.put("/{knowledge_base_id}/retrieval-config", response_model=ApiResponse[RetrievalConfigItem])
async def update_retrieval_config(
    knowledge_base_id: str,
    payload: RetrievalConfigUpdateRequest,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
) -> dict:
    knowledge_base = await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_edit_knowledge_base(db, current_user, knowledge_base)
    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        if value is not None:
            setattr(knowledge_base, field, value)
    await write_audit_log(
        db,
        action="knowledge.retrieval_config_update",
        resource_type="knowledge_base",
        resource_id=knowledge_base_id,
        user_id=current_user.id,
        detail=update_data,
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response(
        to_retrieval_config_item(knowledge_base).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.post("/{knowledge_base_id}/retrieval-test", response_model=ApiResponse[list[RetrievalResultItem]])
async def retrieval_test(
    knowledge_base_id: str,
    payload: RetrievalTestRequest,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
) -> dict:
    await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_view_knowledge_base(db, current_user, knowledge_base_id)
    search_results = await search_knowledge_base(
        db,
        knowledge_base_id=knowledge_base_id,
        query=payload.query,
        top_k=payload.top_k,
    )
    data = [
        RetrievalResultItem(
            chunk_id=item.chunk_id,
            document_id=item.document_id,
            file_name=item.file_name,
            content=item.content,
            score=item.score,
            metadata=item.metadata,
        ).model_dump()
        for item in search_results
    ]
    return success_response(data, request_id=getattr(request.state, "request_id", None))


async def get_eval_set_or_404(db: DbSession, knowledge_base_id: str, eval_set_id: str) -> RagEvalSet:
    result = await db.execute(
        select(RagEvalSet).where(
            RagEvalSet.id == eval_set_id,
            RagEvalSet.knowledge_base_id == knowledge_base_id,
        )
    )
    eval_set = result.scalar_one_or_none()
    if eval_set is None:
        raise AppException("评测集不存在", code=404304, status_code=404)
    return eval_set


@router.get("/{knowledge_base_id}/eval-sets", response_model=ApiResponse[list[RagEvalSetItem]])
async def list_eval_sets(
    knowledge_base_id: str,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
) -> dict:
    await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_view_knowledge_base(db, current_user, knowledge_base_id)
    result = await db.execute(
        select(RagEvalSet).where(RagEvalSet.knowledge_base_id == knowledge_base_id).order_by(RagEvalSet.created_at.desc())
    )
    data = [(await to_eval_set_item(db, item)).model_dump() for item in result.scalars().all()]
    return success_response(data, request_id=getattr(request.state, "request_id", None))


@router.post("/{knowledge_base_id}/eval-sets", response_model=ApiResponse[RagEvalSetItem])
async def create_eval_set(
    knowledge_base_id: str,
    payload: RagEvalSetCreateRequest,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
) -> dict:
    knowledge_base = await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_edit_knowledge_base(db, current_user, knowledge_base)
    eval_set = RagEvalSet(
        knowledge_base_id=knowledge_base_id,
        name=payload.name,
        description=payload.description,
        created_by=current_user.id,
    )
    db.add(eval_set)
    await db.flush()
    await write_audit_log(
        db,
        action="knowledge.eval_set_create",
        resource_type="rag_eval_set",
        resource_id=eval_set.id,
        user_id=current_user.id,
        detail=payload.model_dump(),
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response(
        (await to_eval_set_item(db, eval_set)).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.get(
    "/{knowledge_base_id}/eval-sets/{eval_set_id}/cases",
    response_model=ApiResponse[list[RagEvalCaseItem]],
)
async def list_eval_cases(
    knowledge_base_id: str,
    eval_set_id: str,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
) -> dict:
    await get_eval_set_or_404(db, knowledge_base_id, eval_set_id)
    await ensure_can_view_knowledge_base(db, current_user, knowledge_base_id)
    result = await db.execute(
        select(RagEvalCase).where(RagEvalCase.eval_set_id == eval_set_id).order_by(RagEvalCase.created_at.asc())
    )
    return success_response(
        [to_eval_case_item(item).model_dump() for item in result.scalars().all()],
        request_id=getattr(request.state, "request_id", None),
    )


@router.post(
    "/{knowledge_base_id}/eval-sets/{eval_set_id}/cases",
    response_model=ApiResponse[RagEvalCaseItem],
)
async def create_eval_case(
    knowledge_base_id: str,
    eval_set_id: str,
    payload: RagEvalCaseCreateRequest,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
) -> dict:
    knowledge_base = await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_edit_knowledge_base(db, current_user, knowledge_base)
    await get_eval_set_or_404(db, knowledge_base_id, eval_set_id)
    eval_case = RagEvalCase(
        eval_set_id=eval_set_id,
        question=payload.question,
        expected_answer=payload.expected_answer,
        expected_sources=payload.expected_sources,
        should_answer=payload.should_answer,
        tags=payload.tags,
    )
    db.add(eval_case)
    await db.flush()
    await write_audit_log(
        db,
        action="knowledge.eval_case_create",
        resource_type="rag_eval_case",
        resource_id=eval_case.id,
        user_id=current_user.id,
        detail=payload.model_dump(),
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return success_response(to_eval_case_item(eval_case).model_dump(), request_id=getattr(request.state, "request_id", None))


@router.post(
    "/{knowledge_base_id}/eval-sets/{eval_set_id}/runs",
    response_model=ApiResponse[RagEvalRunItem],
)
async def run_eval_set(
    knowledge_base_id: str,
    eval_set_id: str,
    payload: RagEvalRunCreateRequest,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
) -> dict:
    knowledge_base = await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_edit_knowledge_base(db, current_user, knowledge_base)
    eval_set = await get_eval_set_or_404(db, knowledge_base_id, eval_set_id)
    case_count = await count_eval_cases(db, eval_set.id)
    if case_count == 0:
        raise AppException("评测集没有问题", code=400306, status_code=400)
    run_id = str(uuid4())
    run = RagEvalRun(
        id=run_id,
        eval_set_id=eval_set.id,
        knowledge_base_id=knowledge_base_id,
        status="pending",
        created_by=current_user.id,
    )
    task = Task(
        task_type="rag_evaluation",
        status="pending",
        progress=0,
        title=f"RAG 评测: {eval_set.name}",
        payload={"run_id": run_id, "knowledge_base_id": knowledge_base_id, "top_k": payload.top_k or knowledge_base.top_k},
        created_by=current_user.id,
    )
    db.add(run)
    db.add(task)
    await db.flush()
    run.task_id = task.id
    await write_audit_log(
        db,
        action="knowledge.eval_run_create",
        resource_type="rag_eval_run",
        resource_id=run.id,
        user_id=current_user.id,
        detail={"eval_set_id": eval_set_id, "case_count": case_count},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    try:
        job_id = await enqueue_rag_evaluation(run.id, task.id)
    except Exception as exc:
        run.status = "failed"
        task.status = "failed"
        task.progress = 100
        task.error_message = f"评测任务入队失败: {exc}"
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
        title="RAG 评测任务已入队",
        detail={"worker_job_id": job_id, "run_id": run.id},
    )
    await db.commit()
    return success_response(
        (await to_eval_run_item(db, run)).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )


@router.get("/{knowledge_base_id}/eval-runs/{run_id}", response_model=ApiResponse[RagEvalRunItem])
async def get_eval_run(
    knowledge_base_id: str,
    run_id: str,
    request: Request,
    db: DbSession,
    current_user: CanViewKnowledge,
) -> dict:
    await get_knowledge_base_or_404(db, knowledge_base_id)
    await ensure_can_view_knowledge_base(db, current_user, knowledge_base_id)
    run = await db.get(RagEvalRun, run_id)
    if run is None or run.knowledge_base_id != knowledge_base_id:
        raise AppException("评测运行不存在", code=404305, status_code=404)
    return success_response(
        (await to_eval_run_item(db, run, include_results=True)).model_dump(),
        request_id=getattr(request.state, "request_id", None),
    )
