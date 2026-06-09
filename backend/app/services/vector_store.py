from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import get_settings
from backend.app.core.milvus import CONTENT_MAX_LENGTH, milvus_manager
from backend.app.models import Document, DocumentChunk, KnowledgeBase
from backend.app.services.embedding import cosine_similarity, embedding_service
from backend.app.services.reranker import rerank_results
from backend.app.services.vector_store_types import KnowledgeSearchResult


async def search_knowledge_base(
    db: AsyncSession,
    *,
    knowledge_base_id: str,
    query: str,
    top_k: int | None = None,
) -> list[KnowledgeSearchResult]:
    settings = get_settings()
    knowledge_base = await db.get(KnowledgeBase, knowledge_base_id)
    effective_top_k = top_k or knowledge_base.top_k if knowledge_base is not None else top_k or 5
    reranker_enabled = knowledge_base.reranker_enabled if knowledge_base is not None else settings.reranker_enabled
    candidate_k = effective_top_k
    if reranker_enabled:
        candidate_k = max(effective_top_k, effective_top_k * settings.reranker_candidate_multiplier)

    if settings.vector_store_provider == "milvus":
        results = search_milvus(knowledge_base_id=knowledge_base_id, query=query, top_k=max(candidate_k, effective_top_k * 4))
        results = await filter_latest_documents(db, results)
        results = results[:candidate_k]
    else:
        results = await search_local(
            db,
            knowledge_base_id=knowledge_base_id,
            query=query,
            top_k=candidate_k,
        )

    if reranker_enabled:
        return await rerank_results(query=query, results=results, top_k=effective_top_k)

    return results[:effective_top_k]


async def index_chunks(
    chunks: list[DocumentChunk],
    *,
    knowledge_base_id: str,
    document: Document,
) -> None:
    if get_settings().vector_store_provider != "milvus" or not chunks:
        return

    collection = milvus_manager.get_collection()
    ids = [chunk.id for chunk in chunks]
    vectors = embedding_service.embed_texts([chunk.content for chunk in chunks])
    contents = [chunk.content[:CONTENT_MAX_LENGTH] for chunk in chunks]
    metadatas = [
        {
            **chunk.chunk_metadata,
            "knowledge_base_id": knowledge_base_id,
            "document_id": document.id,
            "chunk_id": chunk.id,
            "file_name": document.file_name,
            "source_key": document.source_key,
            "version": document.version,
            "is_latest": document.is_latest,
        }
        for chunk in chunks
    ]
    collection.insert([ids, vectors, contents, metadatas])
    collection.flush()


def delete_document_vectors(document_id: str) -> None:
    if get_settings().vector_store_provider != "milvus":
        return

    collection = milvus_manager.get_collection()
    collection.delete(f'metadata["document_id"] == "{document_id}"')
    collection.flush()


async def search_local(
    db: AsyncSession,
    *,
    knowledge_base_id: str,
    query: str,
    top_k: int,
) -> list[KnowledgeSearchResult]:
    query_vector = embedding_service.embed_text(query)
    result = await db.execute(
        select(DocumentChunk, Document)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            Document.knowledge_base_id == knowledge_base_id,
            Document.index_status == "indexed",
            Document.is_latest.is_(True),
        )
        .order_by(DocumentChunk.created_at.desc())
    )

    rows = result.all()
    chunk_vectors = embedding_service.embed_texts([chunk.content for chunk, _ in rows])

    scored_results: list[KnowledgeSearchResult] = []
    for (chunk, document), chunk_vector in zip(rows, chunk_vectors, strict=True):
        score = cosine_similarity(query_vector, chunk_vector)
        scored_results.append(
            KnowledgeSearchResult(
                chunk_id=chunk.id,
                document_id=document.id,
                file_name=document.file_name,
                content=chunk.content,
                score=round(score, 6),
                metadata=chunk.chunk_metadata,
            )
        )

    scored_results.sort(key=lambda item: item.score, reverse=True)
    return scored_results[:top_k]


async def filter_latest_documents(
    db: AsyncSession,
    results: list[KnowledgeSearchResult],
) -> list[KnowledgeSearchResult]:
    document_ids = {item.document_id for item in results if item.document_id}
    if not document_ids:
        return []

    result = await db.execute(
        select(Document.id).where(
            Document.id.in_(document_ids),
            Document.index_status == "indexed",
            Document.is_latest.is_(True),
        )
    )
    allowed_ids = set(result.scalars().all())
    return [item for item in results if item.document_id in allowed_ids]


def search_milvus(
    *,
    knowledge_base_id: str,
    query: str,
    top_k: int,
) -> list[KnowledgeSearchResult]:
    query_vector = embedding_service.embed_text(query)
    collection = milvus_manager.get_collection()
    results = collection.search(
        data=[query_vector],
        anns_field="vector",
        param={"metric_type": "COSINE", "params": {"nprobe": 10}},
        limit=top_k,
        expr=f'metadata["knowledge_base_id"] == "{knowledge_base_id}"',
        output_fields=["id", "content", "metadata"],
    )

    search_results: list[KnowledgeSearchResult] = []
    for hits in results:
        for hit in hits:
            metadata = hit.entity.get("metadata") or {}
            search_results.append(
                KnowledgeSearchResult(
                    chunk_id=metadata.get("chunk_id") or hit.entity.get("id"),
                    document_id=metadata.get("document_id", ""),
                    file_name=metadata.get("file_name", ""),
                    content=hit.entity.get("content") or "",
                    score=round(float(hit.distance), 6),
                    metadata=metadata,
                )
            )

    return search_results
