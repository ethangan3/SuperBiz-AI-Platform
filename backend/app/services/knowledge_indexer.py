from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import get_settings
from backend.app.core.database import AsyncSessionLocal
from backend.app.models import Document, DocumentChunk, KnowledgeBase, Task
from backend.app.services.document_parser import parse_text_file
from backend.app.services.document_splitter import document_splitter
from backend.app.services.task_events import write_task_event, write_task_log
from backend.app.services.vector_store import delete_document_vectors, index_chunks


def utc_now() -> datetime:
    return datetime.now(UTC)


async def index_document(
    db: AsyncSession,
    *,
    document: Document,
    task: Task,
) -> None:
    async def cancel_if_requested() -> bool:
        await db.refresh(task)
        if task.cancel_requested_at is None:
            return False
        task.status = "canceled"
        task.progress = 100
        task.completed_at = utc_now()
        if document.parse_status == "parsing":
            document.parse_status = "uploaded"
        document.index_status = "pending"
        await write_task_event(
            db,
            source="task",
            task_id=task.id,
            event_type="canceled",
            level="warn",
            title="文档索引任务已取消",
        )
        await db.flush()
        return True

    if await cancel_if_requested():
        return

    task.status = "running"
    task.progress = 10
    task.started_at = utc_now()
    task.error_message = None
    document.parse_status = "parsing"
    document.index_status = "running"
    await write_task_event(
        db,
        source="task",
        task_id=task.id,
        event_type="worker_start",
        title="开始索引文档",
        detail={"document_id": document.id, "file_name": document.file_name},
    )
    await db.flush()
    parse_completed = False

    try:
        content = await parse_text_file(document.file_path)
        if await cancel_if_requested():
            return
        document.parse_status = "parsed"
        parse_completed = True
        task.progress = 25
        await write_task_event(
            db,
            source="task",
            task_id=task.id,
            event_type="parsed",
            title="文档解析完成",
            detail={"file_name": document.file_name},
        )
        await db.flush()

        knowledge_base = await db.get(KnowledgeBase, document.knowledge_base_id)
        chunks = document_splitter.split(
            content,
            file_path=document.file_path,
            file_type=document.file_type,
            chunk_size=knowledge_base.chunk_size if knowledge_base else None,
            chunk_overlap=knowledge_base.chunk_overlap if knowledge_base else None,
        )
        if await cancel_if_requested():
            return
        task.progress = 45
        await write_task_event(
            db,
            source="task",
            task_id=task.id,
            event_type="split",
            title="文档切分完成",
            detail={"chunk_count": len(chunks)},
        )
        await db.flush()

        delete_document_vectors(document.id)
        await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
        await db.flush()

        chunk_models: list[DocumentChunk] = []
        for chunk in chunks:
            chunk_model = DocumentChunk(
                document_id=document.id,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                chunk_metadata={
                    **chunk.metadata,
                    "source_key": document.source_key,
                    "version": document.version,
                    "is_latest": document.is_latest,
                    "chunk_size": knowledge_base.chunk_size if knowledge_base else get_settings().chunk_max_size,
                    "chunk_overlap": knowledge_base.chunk_overlap if knowledge_base else get_settings().chunk_overlap,
                    "embedding_provider": knowledge_base.embedding_provider if knowledge_base else get_settings().embedding_provider,
                    "embedding_model": knowledge_base.embedding_model if knowledge_base else get_settings().dashscope_embedding_model,
                },
            )
            db.add(chunk_model)
            chunk_models.append(chunk_model)

        await db.flush()
        task.progress = 60

        for chunk_model in chunk_models:
            chunk_model.vector_id = chunk_model.id

        task.progress = 75
        await db.flush()
        if await cancel_if_requested():
            return
        await index_chunks(
            chunk_models,
            knowledge_base_id=document.knowledge_base_id,
            document=document,
        )
        task.progress = 90
        await write_task_event(
            db,
            source="task",
            task_id=task.id,
            event_type="indexed",
            title="向量索引写入完成",
            detail={"chunk_count": len(chunk_models), "vector_store": get_settings().vector_store_provider},
        )
        await db.flush()

        document.index_status = "indexed"
        task.status = "success"
        task.progress = 100
        task.result = {
            "document_id": document.id,
            "chunk_count": len(chunk_models),
            "vector_store": get_settings().vector_store_provider,
        }
        task.completed_at = utc_now()
        await write_task_event(
            db,
            source="task",
            task_id=task.id,
            event_type="worker_done",
            title="文档索引任务完成",
            detail=task.result,
        )
    except Exception as exc:
        document.index_status = "failed"
        if not parse_completed:
            document.parse_status = "failed"
        task.status = "failed"
        task.progress = 100
        task.error_message = str(exc)
        task.completed_at = utc_now()
        await write_task_event(
            db,
            source="task",
            task_id=task.id,
            event_type="worker_failed",
            level="error",
            title="文档索引任务失败",
            message=str(exc),
        )
        await write_task_log(
            db,
            source="task",
            task_id=task.id,
            level="error",
            message=str(exc),
            detail={"document_id": document.id, "file_name": document.file_name},
        )


async def run_document_index_task(document_id: str, task_id: str) -> None:
    async with AsyncSessionLocal() as db:
        document = await db.get(Document, document_id)
        task = await db.get(Task, task_id)

        if document is None or task is None:
            return

        await index_document(db, document=document, task=task)
        await db.commit()
