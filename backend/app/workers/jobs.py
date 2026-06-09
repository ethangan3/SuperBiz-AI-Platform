from __future__ import annotations

from datetime import UTC, datetime

from backend.app.core.database import AsyncSessionLocal
from backend.app.models import MCPServer, Task, User
from backend.app.services.aiops_runtime import aiops_runtime_service
from backend.app.services.agent_evaluator import run_agent_evaluation
from backend.app.services.knowledge_indexer import run_document_index_task
from backend.app.services.mcp_client import mcp_client_service
from backend.app.services.rag_evaluator import run_rag_evaluation
from backend.app.services.task_events import write_task_event, write_task_log


def utc_now() -> datetime:
    return datetime.now(UTC)


async def run_document_index_job(ctx, document_id: str, task_id: str) -> None:
    del ctx
    await run_document_index_task(document_id, task_id)


async def run_rag_evaluation_job(ctx, run_id: str, task_id: str) -> None:
    del ctx
    async with AsyncSessionLocal() as db:
        await run_rag_evaluation(db, run_id=run_id, task_id=task_id)
        await db.commit()


async def run_agent_evaluation_job(ctx, run_id: str, task_id: str) -> None:
    del ctx
    async with AsyncSessionLocal() as db:
        await run_agent_evaluation(db, run_id=run_id, task_id=task_id)
        await db.commit()


async def run_aiops_diagnosis_job(ctx, task_id: str, user_id: str) -> None:
    del ctx
    async with AsyncSessionLocal() as db:
        task = await aiops_runtime_service.get_task(db, task_id)
        user = await db.get(User, user_id)
        if user is None:
            task.status = "failed"
            task.progress = 100
            task.error_message = "用户不存在，无法执行诊断任务"
            task.completed_at = utc_now()
            await write_task_event(
                db,
                source="aiops",
                task_id=task.id,
                event_type="failed",
                level="error",
                title="诊断任务失败",
                message=task.error_message,
            )
            await db.commit()
            return

        if task.cancel_requested_at is not None:
            task.status = "canceled"
            task.progress = 100
            task.completed_at = utc_now()
            await write_task_event(
                db,
                source="aiops",
                task_id=task.id,
                event_type="canceled",
                level="warn",
                title="诊断任务已取消",
            )
            await db.commit()
            return

        await write_task_event(
            db,
            source="aiops",
            task_id=task.id,
            event_type="worker_start",
            title="Worker 开始执行 AIOps 诊断",
        )
        await db.commit()

        try:
            await aiops_runtime_service.run_diagnosis(db, task_id=task.id, current_user=user)
            task.progress = 100
            task.error_message = None
            await write_task_event(
                db,
                source="aiops",
                task_id=task.id,
                event_type="worker_done",
                title="Worker 完成 AIOps 诊断",
            )
            await db.commit()
        except Exception as exc:
            task.status = "failed"
            task.progress = 100
            task.error_message = str(exc)
            task.completed_at = utc_now()
            await write_task_event(
                db,
                source="aiops",
                task_id=task.id,
                event_type="worker_failed",
                level="error",
                title="Worker 执行 AIOps 诊断失败",
                message=str(exc),
            )
            await write_task_log(
                db,
                source="aiops",
                task_id=task.id,
                level="error",
                message=str(exc),
            )
            await db.commit()
            raise


async def sync_mcp_server_tools_job(ctx, server_id: str, task_id: str, user_id: str) -> None:
    del ctx, user_id
    async with AsyncSessionLocal() as db:
        task = await db.get(Task, task_id)
        server = await db.get(MCPServer, server_id)
        if task is None or server is None:
            return

        if task.cancel_requested_at is not None:
            task.status = "canceled"
            task.progress = 100
            task.completed_at = utc_now()
            await write_task_event(
                db,
                source="mcp",
                task_id=task.id,
                event_type="canceled",
                level="warn",
                title="MCP 工具同步已取消",
            )
            await db.commit()
            return

        task.status = "running"
        task.progress = 20
        task.started_at = utc_now()
        await write_task_event(
            db,
            source="mcp",
            task_id=task.id,
            event_type="worker_start",
            title=f"开始同步 MCP Server: {server.name}",
        )
        await db.commit()

        try:
            result = await mcp_client_service.sync_server_tools(db, server)
            task.status = "success"
            task.progress = 100
            task.result = result
            task.error_message = None
            task.completed_at = utc_now()
            await write_task_event(
                db,
                source="mcp",
                task_id=task.id,
                event_type="worker_done",
                title="MCP 工具同步完成",
                detail=result,
            )
            await db.commit()
        except Exception as exc:
            task.status = "failed"
            task.progress = 100
            task.error_message = str(exc)
            task.completed_at = utc_now()
            await write_task_event(
                db,
                source="mcp",
                task_id=task.id,
                event_type="worker_failed",
                level="error",
                title="MCP 工具同步失败",
                message=str(exc),
            )
            await write_task_log(
                db,
                source="mcp",
                task_id=task.id,
                level="error",
                message=str(exc),
            )
            await db.commit()
            raise
