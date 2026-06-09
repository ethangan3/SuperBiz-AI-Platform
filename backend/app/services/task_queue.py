from __future__ import annotations

from urllib.parse import urlparse

from backend.app.core.config import get_settings


def redis_settings_from_url(redis_url: str):
    from arq.connections import RedisSettings

    parsed = urlparse(redis_url)
    database = parsed.path.lstrip("/")
    return RedisSettings(
        host=parsed.hostname or "127.0.0.1",
        port=parsed.port or 6379,
        database=int(database or 0),
        password=parsed.password,
    )


async def enqueue_job(function: str, *args) -> str:
    from arq import create_pool

    settings = get_settings()
    redis = await create_pool(redis_settings_from_url(settings.redis_url))
    try:
        job = await redis.enqueue_job(function, *args)
        if job is None:
            raise RuntimeError(f"failed to enqueue job: {function}")
        return job.job_id
    finally:
        await redis.close()


async def enqueue_document_index(document_id: str, task_id: str) -> str:
    return await enqueue_job("run_document_index_job", document_id, task_id)


async def enqueue_rag_evaluation(run_id: str, task_id: str) -> str:
    return await enqueue_job("run_rag_evaluation_job", run_id, task_id)


async def enqueue_agent_evaluation(run_id: str, task_id: str) -> str:
    return await enqueue_job("run_agent_evaluation_job", run_id, task_id)


async def enqueue_aiops_diagnosis(task_id: str, user_id: str) -> str:
    return await enqueue_job("run_aiops_diagnosis_job", task_id, user_id)


async def enqueue_mcp_tool_sync(server_id: str, task_id: str, user_id: str) -> str:
    return await enqueue_job("sync_mcp_server_tools_job", server_id, task_id, user_id)
