import asyncio
import json
import logging
import re
import urllib.error
import urllib.request
from typing import Any

from backend.app.core.config import get_settings
from backend.app.services.vector_store_types import KnowledgeSearchResult


TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")
logger = logging.getLogger("backend.reranker")


async def rerank_results(
    *,
    query: str,
    results: list[KnowledgeSearchResult],
    top_k: int,
) -> list[KnowledgeSearchResult]:
    settings = get_settings()

    if not results:
        return []

    if settings.reranker_provider == "dashscope":
        try:
            return await asyncio.to_thread(
                rerank_with_dashscope,
                query=query,
                results=results,
                top_k=top_k,
            )
        except Exception:
            logger.warning("DashScope rerank failed, fallback to local reranker", exc_info=True)

    return rerank_locally(query=query, results=results, top_k=top_k)


def rerank_locally(
    *,
    query: str,
    results: list[KnowledgeSearchResult],
    top_k: int,
) -> list[KnowledgeSearchResult]:
    query_tokens = set(tokenize(query))

    if not query_tokens:
        return results[:top_k]

    reranked: list[KnowledgeSearchResult] = []
    for result in results:
        content_tokens = set(tokenize(result.content))
        lexical_score = len(query_tokens & content_tokens) / max(len(query_tokens), 1)
        vector_score = normalize_vector_score(result.score)
        final_score = round((vector_score * 0.75) + (lexical_score * 0.25), 6)
        reranked.append(
            KnowledgeSearchResult(
                chunk_id=result.chunk_id,
                document_id=result.document_id,
                file_name=result.file_name,
                content=result.content,
                score=final_score,
                metadata={
                    **result.metadata,
                    "vector_score": result.score,
                    "lexical_score": round(lexical_score, 6),
                },
            )
        )

    reranked.sort(key=lambda item: item.score, reverse=True)
    return reranked[:top_k]


def rerank_with_dashscope(
    *,
    query: str,
    results: list[KnowledgeSearchResult],
    top_k: int,
) -> list[KnowledgeSearchResult]:
    settings = get_settings()

    if not settings.dashscope_api_key:
        raise ValueError("DashScope API key is not configured")

    response_data = request_dashscope_rerank(
        query=query,
        documents=[result.content or " " for result in results],
        top_k=min(top_k, len(results)),
    )
    response_results = extract_dashscope_results(response_data)
    reranked: list[KnowledgeSearchResult] = []

    for item in response_results:
        index = parse_int(item.get("index"))
        if index is None or index < 0 or index >= len(results):
            continue

        rerank_score = parse_float(item.get("relevance_score"))
        if rerank_score is None:
            continue

        source = results[index]
        reranked.append(
            KnowledgeSearchResult(
                chunk_id=source.chunk_id,
                document_id=source.document_id,
                file_name=source.file_name,
                content=source.content,
                score=round(rerank_score, 6),
                metadata={
                    **source.metadata,
                    "vector_score": source.score,
                    "rerank_score": round(rerank_score, 6),
                    "reranker_model": settings.dashscope_rerank_model,
                    "reranker_provider": "dashscope",
                },
            )
        )

    if not reranked:
        raise ValueError("DashScope rerank returned no valid results")

    reranked.sort(key=lambda item: item.score, reverse=True)
    return reranked[:top_k]


def request_dashscope_rerank(
    *,
    query: str,
    documents: list[str],
    top_k: int,
) -> dict[str, Any]:
    settings = get_settings()
    payload = build_dashscope_rerank_payload(query=query, documents=documents, top_k=top_k)
    request = urllib.request.Request(
        settings.dashscope_rerank_url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {settings.dashscope_api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=settings.reranker_timeout_seconds,
        ) as response:
            response_body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"DashScope rerank HTTP {exc.code}: {error_body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"DashScope rerank request failed: {exc.reason}") from exc

    parsed = json.loads(response_body)
    if not isinstance(parsed, dict):
        raise ValueError("DashScope rerank returned invalid JSON")

    return parsed


def build_dashscope_rerank_payload(
    *,
    query: str,
    documents: list[str],
    top_k: int,
) -> dict[str, Any]:
    settings = get_settings()

    if settings.dashscope_rerank_model == "qwen3-rerank":
        payload: dict[str, Any] = {
            "model": settings.dashscope_rerank_model,
            "query": query,
            "documents": documents,
            "top_n": top_k,
            "return_documents": False,
        }
        if settings.dashscope_rerank_instruct:
            payload["instruct"] = settings.dashscope_rerank_instruct
        return payload

    return {
        "model": settings.dashscope_rerank_model,
        "input": {
            "query": query,
            "documents": documents,
        },
        "parameters": {
            "return_documents": False,
            "top_n": top_k,
        },
    }


def extract_dashscope_results(response_data: dict[str, Any]) -> list[dict[str, Any]]:
    direct_results = response_data.get("results")
    if isinstance(direct_results, list):
        return [item for item in direct_results if isinstance(item, dict)]

    output = response_data.get("output")
    if not isinstance(output, dict):
        raise ValueError("DashScope rerank response missing results")

    results = output.get("results")
    if not isinstance(results, list):
        raise ValueError("DashScope rerank response missing results")

    return [item for item in results if isinstance(item, dict)]


def parse_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def tokenize(text: str) -> list[str]:
    return TOKEN_PATTERN.findall(text.lower())


def normalize_vector_score(score: float) -> float:
    if score < 0:
        return max(0.0, min((score + 1.0) / 2.0, 1.0))
    return max(0.0, min(score, 1.0))
