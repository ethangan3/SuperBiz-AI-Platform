from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import get_settings
from backend.app.core.exceptions import AppException
from backend.app.context.compression import compress_generic_tool_result
from backend.app.models import Agent, AgentRun, AIOpsDiagnosisEvent, AIOpsDiagnosisTask, MCPServer, Tool, User
from backend.app.services.llm import llm_service
from backend.app.services.mcp_client import mcp_client_service


logger = logging.getLogger("backend.aiops_runtime")


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class DiagnosisStep:
    id: str
    title: str
    tool_name: str
    arguments: dict[str, Any]
    reason: str
    preferred_server_keywords: tuple[str, ...] = ()


class AIOpsRuntimeService:
    async def run_diagnosis(
        self,
        db: AsyncSession,
        *,
        task_id: str,
        current_user: User,
    ) -> AIOpsDiagnosisTask:
        task = await self.get_task(db, task_id)
        agent = await self.get_aiops_agent(db)
        await db.execute(delete(AIOpsDiagnosisEvent).where(AIOpsDiagnosisEvent.task_id == task.id))

        task.status = "running"
        task.progress = 5
        task.report = None
        task.evidence = []
        task.error_message = None
        task.started_at = utc_now()
        task.completed_at = None
        started_at = time.perf_counter()
        agent_run = None
        if agent is not None:
            agent_run = AgentRun(
                agent_id=agent.id,
                user_id=current_user.id,
                status="running",
                input_summary=f"{task.service_name} / {task.alert_name}",
                model=get_settings().llm_model,
                run_metadata={
                    "architecture": "plan_execute_replan",
                    "diagnosis_task_id": task.id,
                    "cluster": task.cluster,
                    "namespace": task.namespace,
                    "service_name": task.service_name,
                    "alert_name": task.alert_name,
                },
            )
            db.add(agent_run)
        await db.commit()

        sequence = 0

        async def emit(event_type: str, title: str, detail: dict[str, Any] | None = None) -> None:
            nonlocal sequence
            sequence += 1
            db.add(
                AIOpsDiagnosisEvent(
                    task_id=task.id,
                    sequence=sequence,
                    event_type=event_type,
                    title=title,
                    detail=detail or {},
                )
            )
            await db.commit()

        async def cancel_if_requested() -> bool:
            await db.refresh(task)
            if task.cancel_requested_at is None:
                return False
            if task.status != "canceled":
                task.status = "canceled"
                task.progress = 100
                task.completed_at = utc_now()
                task.error_message = None
                task.report = "诊断任务已取消"
                if agent_run is not None:
                    agent_run.status = "canceled"
                    agent_run.duration_ms = int((time.perf_counter() - started_at) * 1000)
                    agent_run.completed_at = utc_now()
                from backend.app.services.aiops_workflow import archive_diagnosis_result

                await archive_diagnosis_result(db, task)
                await db.commit()
                await emit("canceled", "诊断任务已取消", {"status": task.status})
            return True

        try:
            await emit(
                "plan",
                "生成初始诊断计划",
                {"architecture": "plan_execute_replan", "input": summarize_task(task)},
            )
            if await cancel_if_requested():
                return task
            task.progress = 10
            plan = self.create_initial_plan(task)
            await emit("plan_ready", "初始计划已生成", {"steps": [step_to_dict(step) for step in plan]})
            if await cancel_if_requested():
                return task
            task.progress = 15
            await db.commit()

            evidence = await self.execute_steps(
                db,
                task=task,
                steps=plan,
                current_user=current_user,
                agent_id=agent.id if agent else None,
                emit=emit,
                cancel_if_requested=cancel_if_requested,
                progress_start=15,
                progress_end=62,
            )
            if task.status == "canceled" or await cancel_if_requested():
                return task

            task.progress = max(task.progress, 66)
            await emit("replan", "根据已获得证据重新规划", {"evidence_count": len(evidence)})
            follow_up_steps = self.create_follow_up_plan(task, evidence)
            task.progress = 72
            await emit(
                "replan_ready",
                "补充计划已生成" if follow_up_steps else "无需补充计划",
                {"steps": [step_to_dict(step) for step in follow_up_steps]},
            )
            if await cancel_if_requested():
                return task

            if follow_up_steps:
                evidence.extend(
                    await self.execute_steps(
                        db,
                        task=task,
                        steps=follow_up_steps,
                        current_user=current_user,
                        agent_id=agent.id if agent else None,
                        emit=emit,
                        cancel_if_requested=cancel_if_requested,
                        progress_start=72,
                        progress_end=88,
                    )
                )
                if task.status == "canceled" or await cancel_if_requested():
                    return task
            else:
                task.progress = 86
                await db.commit()

            await emit("report", "生成诊断报告", {"evidence_count": len(evidence)})
            if await cancel_if_requested():
                return task
            task.progress = 90
            await db.commit()
            report = await self.compose_report(task, evidence)
            task.status = "success"
            task.progress = 100
            task.evidence = evidence
            task.report = report
            task.error_message = None
            task.completed_at = utc_now()
            if agent_run is not None:
                agent_run.status = "success"
                agent_run.output_summary = report[:1000]
                agent_run.source_count = len(evidence)
                agent_run.duration_ms = int((time.perf_counter() - started_at) * 1000)
                agent_run.completed_at = utc_now()
            from backend.app.services.aiops_workflow import archive_diagnosis_result

            await archive_diagnosis_result(db, task)
            await db.commit()
            await emit("done", "诊断完成", {"status": task.status})
            return task
        except AppException as exc:
            task.status = "failed"
            task.progress = 100
            task.report = f"诊断失败: {exc.message}"
            task.error_message = exc.message
            task.completed_at = utc_now()
            if agent_run is not None:
                agent_run.status = "failed"
                agent_run.error_message = exc.message[:2000]
                agent_run.duration_ms = int((time.perf_counter() - started_at) * 1000)
                agent_run.completed_at = utc_now()
            from backend.app.services.aiops_workflow import archive_diagnosis_result

            await archive_diagnosis_result(db, task)
            await db.commit()
            await emit("failed", "诊断失败", {"error": exc.message})
            raise
        except Exception as exc:
            logger.exception("aiops diagnosis failed task_id=%s", task.id)
            task.status = "failed"
            task.progress = 100
            task.report = f"诊断失败: {exc}"
            task.error_message = str(exc)
            task.completed_at = utc_now()
            if agent_run is not None:
                agent_run.status = "failed"
                agent_run.error_message = str(exc)[:2000]
                agent_run.duration_ms = int((time.perf_counter() - started_at) * 1000)
                agent_run.completed_at = utc_now()
            from backend.app.services.aiops_workflow import archive_diagnosis_result

            await archive_diagnosis_result(db, task)
            await db.commit()
            await emit("failed", "诊断失败", {"error": str(exc)})
            raise AppException(f"AIOps 诊断失败: {exc}", code=500701, status_code=500) from exc

    async def execute_steps(
        self,
        db: AsyncSession,
        *,
        task: AIOpsDiagnosisTask,
        steps: list[DiagnosisStep],
        current_user: User,
        agent_id: str | None,
        emit,
        cancel_if_requested,
        progress_start: int,
        progress_end: int,
    ) -> list[dict[str, Any]]:
        evidence: list[dict[str, Any]] = []
        total_steps = max(len(steps), 1)
        progress_span = max(progress_end - progress_start, 0)
        for index, step in enumerate(steps):
            if await cancel_if_requested():
                return evidence
            task.progress = max(
                task.progress,
                progress_start + int(progress_span * (index / total_steps)),
            )
            await emit(
                "execute",
                f"执行: {step.title}",
                {"tool_name": step.tool_name, "arguments": step.arguments, "reason": step.reason},
            )
            tool = await self.ensure_tool(
                db,
                step.tool_name,
                preferred_server_keywords=step.preferred_server_keywords,
            )
            call_result = await mcp_client_service.call_tool(
                db,
                tool=tool,
                current_user=current_user,
                agent_id=agent_id,
                arguments=step.arguments,
            )
            if await cancel_if_requested():
                return evidence
            payload = extract_tool_payload(call_result["result"])
            evidence_item = {
                "step_id": step.id,
                "title": step.title,
                "tool_name": step.tool_name,
                "arguments": step.arguments,
                "duration_ms": call_result["duration_ms"],
                "payload": payload,
                "summary": summarize_payload(step.tool_name, payload),
            }
            evidence.append(evidence_item)
            task.progress = max(
                task.progress,
                progress_start + int(progress_span * ((index + 1) / total_steps)),
            )
            await emit("evidence", f"获得证据: {step.title}", evidence_item)
        return evidence

    def create_initial_plan(self, task: AIOpsDiagnosisTask) -> list[DiagnosisStep]:
        base_args = {
            "service_name": task.service_name,
            "time_range": task.time_range,
            "cluster": task.cluster,
            "namespace": task.namespace,
        }
        return [
            DiagnosisStep(
                id="alerts",
                title="拉取相关告警",
                tool_name="query_alerts",
                arguments=base_args,
                reason="确认告警级别、时间和标签上下文。",
                preferred_server_keywords=("alertmanager",),
            ),
            DiagnosisStep(
                id="cpu_metric",
                title="检查 CPU 使用率",
                tool_name="query_metrics",
                arguments={**base_args, "metric_name": "cpu_usage"},
                reason="高 CPU 是性能退化与延迟抖动的常见诱因。",
                preferred_server_keywords=("prometheus",),
            ),
            DiagnosisStep(
                id="error_rate_metric",
                title="检查错误率",
                tool_name="query_metrics",
                arguments={**base_args, "metric_name": "error_rate"},
                reason="错误率可以判断是否存在用户可感知故障。",
                preferred_server_keywords=("prometheus",),
            ),
            DiagnosisStep(
                id="error_logs",
                title="检索错误日志",
                tool_name="query_logs",
                arguments={**base_args, "level": "ERROR", "limit": 20},
                reason="错误日志用于定位直接异常和依赖故障。",
                preferred_server_keywords=("loki",),
            ),
        ]

    def create_follow_up_plan(
        self,
        task: AIOpsDiagnosisTask,
        evidence: list[dict[str, Any]],
    ) -> list[DiagnosisStep]:
        base_args = {
            "service_name": task.service_name,
            "time_range": task.time_range,
            "cluster": task.cluster,
            "namespace": task.namespace,
        }
        steps: list[DiagnosisStep] = []
        if has_metric_above(evidence, "cpu_usage", 85):
            steps.append(
                DiagnosisStep(
                    id="cpu_logs",
                    title="补充检索 CPU 相关日志",
                    tool_name="query_logs",
                    arguments={**base_args, "keyword": "cpu", "limit": 20},
                    reason="初始证据显示 CPU 指标异常，需要查找限流、扩缩容或热点日志。",
                    preferred_server_keywords=("loki",),
                )
            )
        if has_error_logs(evidence):
            steps.append(
                DiagnosisStep(
                    id="latency_metric",
                    title="补充检查 P95 延迟",
                    tool_name="query_metrics",
                    arguments={**base_args, "metric_name": "p95_latency_ms"},
                    reason="错误日志存在时，需要判断延迟是否同步劣化。",
                    preferred_server_keywords=("prometheus",),
                )
            )
        if task.alert_name.lower().find("queue") >= 0 or task.service_name.lower().find("worker") >= 0:
            steps.append(
                DiagnosisStep(
                    id="queue_metric",
                    title="补充检查队列积压",
                    tool_name="query_metrics",
                    arguments={**base_args, "metric_name": "queue_backlog"},
                    reason="队列类告警需要确认积压趋势。",
                    preferred_server_keywords=("prometheus",),
                )
            )
        return steps

    async def compose_report(
        self,
        task: AIOpsDiagnosisTask,
        evidence: list[dict[str, Any]],
    ) -> str:
        settings = get_settings()
        if settings.llm_api_key or settings.dashscope_api_key:
            try:
                return await self.compose_report_with_llm(task, evidence)
            except Exception:
                logger.exception("aiops llm report failed task_id=%s fallback to deterministic report", task.id)
        return compose_fallback_report(task, evidence)

    async def compose_report_with_llm(
        self,
        task: AIOpsDiagnosisTask,
        evidence: list[dict[str, Any]],
    ) -> str:
        compressed_evidence = [compress_evidence_for_prompt(item) for item in evidence]
        evidence_text = json.dumps(compressed_evidence, ensure_ascii=False, default=str)
        messages = [
            {
                "role": "system",
                "content": (
                    "你是企业 AIOps 诊断 Agent，采用 Plan-Execute-Replan 架构。"
                    "请只基于工具证据输出诊断报告，包含结论、关键证据、影响范围、处置建议和后续观察。"
                ),
            },
            {
                "role": "user",
                "content": "\n".join(
                    [
                        f"服务: {task.service_name}",
                        f"集群: {task.cluster or '-'}",
                        f"命名空间: {task.namespace or '-'}",
                        f"告警: {task.alert_name}",
                        f"时间范围: {task.time_range}",
                        f"问题描述: {task.problem_description or '-'}",
                        f"工具证据 JSON: {evidence_text[:12000]}",
                    ]
                ),
            },
        ]
        return await llm_service.complete_chat(messages=messages, temperature=0.1)

    async def ensure_tool(
        self,
        db: AsyncSession,
        tool_name: str,
        *,
        preferred_server_keywords: tuple[str, ...] = (),
    ) -> Tool:
        tool = await self.find_tool(
            db,
            tool_name,
            preferred_server_keywords=preferred_server_keywords,
            allow_fallback=False,
        )
        if tool is not None:
            return tool

        server_result = await db.execute(
            select(MCPServer).where(MCPServer.status != "disabled").order_by(MCPServer.created_at.asc())
        )
        servers = prioritize_servers(list(server_result.scalars().all()), preferred_server_keywords)
        for server in servers:
            try:
                await mcp_client_service.sync_server_tools(db, server)
            except Exception:
                logger.exception("mcp tool sync failed server_id=%s name=%s", server.id, server.name)
                continue
            tool = await self.find_tool(
                db,
                tool_name,
                preferred_server_keywords=preferred_server_keywords,
                allow_fallback=False,
            )
            if tool is not None:
                return tool

        tool = await self.find_tool(
            db,
            tool_name,
            preferred_server_keywords=preferred_server_keywords,
            allow_fallback=True,
        )
        if tool is not None:
            return tool

        raise AppException(f"未找到可用 MCP 工具: {tool_name}", code=404602, status_code=404)

    async def find_tool(
        self,
        db: AsyncSession,
        tool_name: str,
        *,
        preferred_server_keywords: tuple[str, ...],
        allow_fallback: bool,
    ) -> Tool | None:
        result = await db.execute(
            select(Tool, MCPServer)
            .join(MCPServer, Tool.server_id == MCPServer.id)
            .where(
                Tool.name == tool_name,
                Tool.status == "enabled",
                MCPServer.status.notin_(["disabled", "offline"]),
            )
            .order_by(MCPServer.created_at.asc())
        )
        candidates = list(result.all())
        for tool, server in candidates:
            if server_matches(server, preferred_server_keywords):
                return tool
        if allow_fallback and candidates:
            return candidates[0][0]
        return None

    async def get_task(self, db: AsyncSession, task_id: str) -> AIOpsDiagnosisTask:
        result = await db.execute(select(AIOpsDiagnosisTask).where(AIOpsDiagnosisTask.id == task_id))
        task = result.scalar_one_or_none()
        if task is None:
            raise AppException("诊断任务不存在", code=404701, status_code=404)
        return task

    async def get_aiops_agent(self, db: AsyncSession) -> Agent | None:
        result = await db.execute(select(Agent).where(Agent.code == "aiops_assistant"))
        return result.scalar_one_or_none()


def summarize_task(task: AIOpsDiagnosisTask) -> dict[str, Any]:
    return {
        "service_name": task.service_name,
        "cluster": task.cluster,
        "namespace": task.namespace,
        "alert_name": task.alert_name,
        "time_range": task.time_range,
        "problem_description": task.problem_description,
    }


def step_to_dict(step: DiagnosisStep) -> dict[str, Any]:
    return {
        "id": step.id,
        "title": step.title,
        "tool_name": step.tool_name,
        "arguments": step.arguments,
        "reason": step.reason,
        "preferred_server_keywords": list(step.preferred_server_keywords),
    }


def extract_tool_payload(result: dict[str, Any]) -> dict[str, Any]:
    structured = result.get("structured_content")
    if isinstance(structured, dict):
        return structured

    text = result.get("text")
    if isinstance(text, str) and text.strip():
        try:
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return {"text": text}

    return {"content": result.get("content", [])}


def compress_evidence_for_prompt(item: dict[str, Any]) -> dict[str, Any]:
    """Return a prompt-safe evidence item with compressed tool payload."""
    payload = item.get("payload")
    tool_name = str(item.get("tool_name") or "")
    if not isinstance(payload, dict):
        payload = {}
    compressed_payload = compress_generic_tool_result({**payload, "tool_name": tool_name})
    return {
        "step_id": item.get("step_id"),
        "title": item.get("title"),
        "tool_name": tool_name,
        "arguments": item.get("arguments"),
        "duration_ms": item.get("duration_ms"),
        "payload": compressed_payload,
        "summary": item.get("summary"),
    }


def summarize_payload(tool_name: str, payload: dict[str, Any]) -> str:
    if isinstance(payload.get("summary"), str):
        return payload["summary"]
    if tool_name == "query_alerts":
        return f"发现 {payload.get('count', 0)} 条相关告警"
    if tool_name == "query_metrics":
        return (
            f"{payload.get('metric_name')} 最新值 {payload.get('latest')}，"
            f"最大值 {payload.get('max')}，均值 {payload.get('avg')}"
        )
    if tool_name == "query_logs":
        return f"匹配 {payload.get('count', 0)} 条日志"
    return "已获得工具结果"


def has_metric_above(evidence: list[dict[str, Any]], metric_name: str, threshold: float) -> bool:
    for item in evidence:
        payload = item.get("payload", {})
        if payload.get("metric_name") == metric_name:
            maximum = payload.get("max")
            if isinstance(maximum, (int, float)) and maximum >= threshold:
                return True
    return False


def server_matches(server: MCPServer, keywords: tuple[str, ...]) -> bool:
    if not keywords:
        return True
    name = server.name.lower()
    description = (server.description or "").lower()
    return any(keyword.lower() in name or keyword.lower() in description for keyword in keywords)


def prioritize_servers(servers: list[MCPServer], keywords: tuple[str, ...]) -> list[MCPServer]:
    return sorted(servers, key=lambda server: 0 if server_matches(server, keywords) else 1)


def has_error_logs(evidence: list[dict[str, Any]]) -> bool:
    for item in evidence:
        if item.get("tool_name") == "query_logs":
            payload = item.get("payload", {})
            count = payload.get("count")
            if isinstance(count, int) and count > 0:
                return True
    return False


def compose_fallback_report(task: AIOpsDiagnosisTask, evidence: list[dict[str, Any]]) -> str:
    evidence_lines = "\n".join(
        f"- {item['title']}: {item.get('summary', '已获得证据')}" for item in evidence
    )
    cpu_hot = has_metric_above(evidence, "cpu_usage", 85)
    error_present = has_error_logs(evidence)
    conclusion = "暂未发现明显异常"
    if cpu_hot and error_present:
        conclusion = "服务存在 CPU 高位运行并伴随错误日志，疑似资源争抢或下游依赖超时导致请求失败。"
    elif cpu_hot:
        conclusion = "服务 CPU 使用率处于高位，建议优先检查扩缩容、热点请求和线程池配置。"
    elif error_present:
        conclusion = "服务存在错误日志，建议优先排查下游依赖、连接池和超时配置。"

    return "\n".join(
        [
            f"# {task.service_name} 诊断报告",
            "",
            "## 结论",
            conclusion,
            "",
            "## 关键证据",
            evidence_lines or "- 暂无证据",
            "",
            "## 建议动作",
            "- 先确认告警窗口内实例 CPU、错误率和 P95 延迟是否同步升高。",
            "- 检查错误日志中的下游依赖、连接池耗尽和超时信息。",
            "- 若 CPU 持续高位，临时扩容并保留现场指标用于后续根因分析。",
            "",
            "## 后续观察",
            "- 观察 15-30 分钟内错误率、延迟和 CPU 是否回落。",
            "- 若问题复现，补充调用更细粒度的实例级日志与链路追踪工具。",
        ]
    )


aiops_runtime_service = AIOpsRuntimeService()
