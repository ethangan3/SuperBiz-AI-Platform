from collections.abc import AsyncGenerator
from datetime import UTC, datetime
import logging
import time
from typing import Any

from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.prebuilt import create_react_agent
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import get_settings
from backend.app.core.exceptions import AppException
from backend.app.context.context_assembler import context_assembler
from backend.app.context.policy import context_policy
from backend.app.context.schemas import Message, RequestContext
from backend.app.memory.retriever import memory_retriever
from backend.app.memory.writer import memory_writer
from backend.app.models import Agent, AgentKnowledgeBase, AgentRun, ChatMessage, ChatSession, KnowledgeBase, User
from backend.app.services.agent_governance import (
    ensure_prompt_version,
    estimate_llm_cost,
    estimate_messages_tokens,
    estimate_token_count,
)
from backend.app.services.llm import llm_service
from backend.app.services.knowledge_acl import get_accessible_knowledge_base_ids
from backend.app.services.vector_store import search_knowledge_base
from backend.app.services.vector_store_types import KnowledgeSearchResult
from backend.app.session.summary_service import summary_service
from backend.app.task.task_manager import task_manager


DEFAULT_AGENT_CODE = "knowledge_qa"
logger = logging.getLogger("backend.agent_runtime")


def utc_now() -> datetime:
    return datetime.now(UTC)


class AgentRuntimeService:
    async def stream_chat(
        self,
        db: AsyncSession,
        *,
        session_id: str,
        current_user: User,
        content: str,
        knowledge_base_ids: list[str],
        top_k: int,
    ) -> AsyncGenerator[dict[str, Any], None]:
        logger.info(
            "agent stream start session_id=%s user_id=%s content_length=%s",
            session_id,
            current_user.id,
            len(content),
        )
        session = await self.get_user_session(db, session_id=session_id, user_id=current_user.id)
        agent = await self.get_session_agent(db, session)
        settings = get_settings()
        history = await self.get_recent_messages(db, session_id=session.id)
        model_name = get_model_config(agent, "model") or settings.llm_model
        prompt_version = await ensure_prompt_version(db, agent)
        logger.info(
            "agent context loaded session_id=%s agent_code=%s history_count=%s",
            session.id,
            agent.code,
            len(history),
        )

        user_message = ChatMessage(
            session_id=session.id,
            role="user",
            content=content,
            message_metadata={},
        )
        db.add(user_message)
        if session.title == "新会话":
            session.title = build_session_title(content)
        session.updated_at = utc_now()
        await db.commit()
        logger.info("user message persisted session_id=%s agent_code=%s", session.id, agent.code)

        started_at = time.perf_counter()
        agent_run = AgentRun(
            agent_id=agent.id,
            user_id=current_user.id,
            session_id=session.id,
            status="running",
            input_summary=content[:1000],
            model=model_name,
            prompt_version_id=prompt_version.id,
            run_metadata={
                "agent_code": agent.code,
                "architecture": "langgraph_react",
                "requested_knowledge_base_ids": knowledge_base_ids,
                "top_k": top_k,
                "prompt_version": prompt_version.version,
            },
        )
        db.add(agent_run)
        await db.commit()

        try:
            yield {
                "type": "agent_start",
                "data": {
                    "agent_id": agent.id,
                    "agent_code": agent.code,
                    "agent_name": agent.name,
                    "agent_run_id": agent_run.id,
                    "session_id": session.id,
                    "architecture": "langgraph_react",
                },
            }

            resolved_kb_ids = await self.resolve_knowledge_base_ids(
                db,
                agent_id=agent.id,
                requested_knowledge_base_ids=knowledge_base_ids,
                current_user=current_user,
            )
            agent_run.run_metadata = {
                **agent_run.run_metadata,
                "resolved_knowledge_base_ids": resolved_kb_ids,
            }
            logger.info(
                "knowledge bases resolved session_id=%s agent_code=%s kb_count=%s",
                session.id,
                agent.code,
                len(resolved_kb_ids),
            )

            collected_sources: dict[str, dict[str, Any]] = {}
            tool_started = False
            tool_call_count = 0
            content_started = False
            context_metadata: dict[str, Any] = {"enabled": settings.context_engineering_enabled}

            @tool("knowledge_retrieve")
            async def knowledge_retrieve(query: str) -> str:
                """Search enterprise knowledge bases for relevant context."""
                logger.info(
                    "tool knowledge_retrieve start session_id=%s kb_count=%s query_length=%s",
                    session.id,
                    len(resolved_kb_ids),
                    len(query),
                )
                sources = await self.retrieve_sources(
                    db,
                    knowledge_base_ids=resolved_kb_ids,
                    query=query,
                    top_k=top_k,
                )
                for source in sources:
                    collected_sources[source["chunk_id"]] = source
                logger.info(
                    "tool knowledge_retrieve end session_id=%s source_count=%s",
                    session.id,
                    len(sources),
                )
                return format_sources_for_prompt(sources)

            logger.info(
                "langgraph react graph create session_id=%s agent_code=%s model=%s",
                session.id,
                agent.code,
                model_name,
            )
            graph_prompt = build_system_prompt(agent)
            messages = self.build_langgraph_messages(history=history, user_question=content)
            if settings.context_engineering_enabled:
                policy_decision = context_policy.decide(content, default_top_k=settings.memory_top_k)
                memories = await memory_retriever.search_memories(
                    db,
                    user_id=current_user.id,
                    query=policy_decision.memory_query,
                    memory_types=policy_decision.memory_types,
                    top_k=policy_decision.memory_top_k,
                ) if settings.memory_enabled else []
                task_state = await task_manager.get_active_task_by_session(
                    db,
                    session_id=session.id,
                    user_id=current_user.id,
                )
                assembled_context = context_assembler.assemble(
                    RequestContext(
                        user_id=current_user.id,
                        session_id=session.id,
                        query=content,
                        system_prompt=graph_prompt,
                        recent_messages=[chat_message_to_context_message(item) for item in history],
                        session_summary=session.summary,
                        task_state=task_state,
                        retrieved_memories=memories,
                        available_tools=[
                            {
                                "name": "knowledge_retrieve",
                                "description": "Search enterprise knowledge bases for relevant context.",
                            }
                        ],
                        context_policy=policy_decision,
                    )
                )
                graph_prompt, messages = self.build_langgraph_messages_from_context(assembled_context.messages)
                context_metadata = {
                    "enabled": True,
                    "version": "context_memory_v2",
                    "policy": policy_decision.model_dump(),
                    "memory_query": policy_decision.memory_query,
                    "budget_report": assembled_context.budget_report,
                    "included": assembled_context.included,
                    "selected_memories": assembled_context.selected_memories,
                    "trimmed_sections": assembled_context.trimmed_sections,
                }
                agent_run.run_metadata = {
                    **agent_run.run_metadata,
                    "context": context_metadata,
                }
                await db.flush()

            input_token_count = estimate_messages_tokens(messages, prompt=graph_prompt)
            graph = create_react_agent(
                model=llm_service.create_langchain_chat_model(
                    model=model_name,
                    temperature=get_model_config(agent, "temperature"),
                    max_tokens=get_model_config(agent, "max_tokens"),
                ),
                tools=[knowledge_retrieve],
                prompt=graph_prompt,
                name=agent.code,
            )
            answer_parts: list[str] = []

            logger.info("langgraph stream begin session_id=%s message_count=%s", session.id, len(messages))
            async for message, _metadata in graph.astream(
                {"messages": messages},
                stream_mode="messages",
            ):
                if has_tool_call(message) and not tool_started:
                    tool_started = True
                    yield {
                        "type": "tool_call",
                        "data": {
                            "tool": "knowledge_retrieve",
                            "status": "start",
                            "knowledge_base_ids": resolved_kb_ids,
                        },
                    }

                if isinstance(message, ToolMessage):
                    tool_call_count += 1
                    sources = list(collected_sources.values())
                    yield {
                        "type": "retrieval",
                        "data": {
                            "sources": sources,
                        },
                    }
                    yield {
                        "type": "tool_call",
                        "data": {
                            "tool": "knowledge_retrieve",
                            "status": "end",
                            "source_count": len(sources),
                        },
                    }
                    continue

                if isinstance(message, AIMessageChunk) and not has_tool_call(message):
                    text = extract_message_text(message)
                    if text:
                        if not content_started:
                            content_started = True
                            logger.info("llm content stream started session_id=%s", session.id)
                        answer_parts.append(text)
                        yield {
                            "type": "content",
                            "data": text,
                        }

            answer = "".join(answer_parts).strip()
            sources = list(collected_sources.values())
            if settings.context_engineering_enabled:
                context_metadata = {
                    **context_metadata,
                    "selected_doc_ids": [source.get("chunk_id") for source in sources if source.get("chunk_id")],
                    "selected_docs": [
                        {
                            "chunk_id": source.get("chunk_id"),
                            "document_id": source.get("document_id"),
                            "file_name": source.get("file_name"),
                            "score": source.get("score"),
                        }
                        for source in sources
                    ],
                    "selected_doc_count": len(sources),
                }
            assistant_message = ChatMessage(
                session_id=session.id,
                role="assistant",
                content=answer,
                message_metadata={
                    "agent_id": agent.id,
                    "agent_code": agent.code,
                    "agent_architecture": "langgraph_react",
                    "agent_run_id": agent_run.id,
                    "sources": sources,
                    "llm_model": model_name,
                    "context": context_metadata,
                },
            )
            db.add(assistant_message)
            memory_update = await self.update_context_memory_after_turn(
                db,
                settings=settings,
                session=session,
                current_user=current_user,
                history=[*history, user_message, assistant_message],
                user_content=content,
                source_message_id=user_message.id,
            )
            assistant_message.message_metadata = {
                **assistant_message.message_metadata,
                "memory_update": memory_update,
            }
            agent_run.status = "success"
            agent_run.output_summary = answer[:1000]
            agent_run.source_count = len(sources)
            agent_run.duration_ms = int((time.perf_counter() - started_at) * 1000)
            agent_run.input_tokens = input_token_count
            agent_run.output_tokens = estimate_token_count(answer)
            agent_run.total_tokens = agent_run.input_tokens + agent_run.output_tokens
            agent_run.estimated_cost = estimate_llm_cost(agent_run.input_tokens, agent_run.output_tokens)
            agent_run.tool_call_count = tool_call_count
            agent_run.completed_at = utc_now()
            agent_run.run_metadata = {
                **agent_run.run_metadata,
                "context": context_metadata,
                "memory_update": memory_update,
                "token_estimation": {
                    "input_tokens": agent_run.input_tokens,
                    "output_tokens": agent_run.output_tokens,
                    "total_tokens": agent_run.total_tokens,
                    "estimated_cost": agent_run.estimated_cost,
                },
                "tool_call_count": tool_call_count,
            }
            session.updated_at = utc_now()
            await db.commit()
            logger.info(
                "agent stream done session_id=%s answer_length=%s source_count=%s",
                session.id,
                len(answer),
                len(sources),
            )

            yield {
                "type": "done",
                "data": {
                    "message": serialize_message(assistant_message),
                    "agent_run_id": agent_run.id,
                    "sources": sources,
                },
            }
        except Exception as exc:
            await db.rollback()
            await self.mark_agent_run_failed(
                db,
                agent_run_id=agent_run.id,
                started_at=started_at,
                error_message=str(exc),
            )
            raise

    async def get_user_session(
        self,
        db: AsyncSession,
        *,
        session_id: str,
        user_id: str,
    ) -> ChatSession:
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

    async def get_session_agent(self, db: AsyncSession, session: ChatSession) -> Agent:
        if session.agent_id:
            result = await db.execute(select(Agent).where(Agent.id == session.agent_id))
        else:
            result = await db.execute(select(Agent).where(Agent.code == DEFAULT_AGENT_CODE))

        agent = result.scalar_one_or_none()
        if agent is None or agent.status != "enabled" or agent.lifecycle_status == "disabled":
            raise AppException("Agent 不存在或未启用", code=404501, status_code=404)
        return agent

    async def get_recent_messages(self, db: AsyncSession, *, session_id: str) -> list[ChatMessage]:
        settings = get_settings()
        result = await db.execute(
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.created_at.desc())
            .limit(settings.recent_message_limit or settings.llm_history_limit)
        )
        return list(reversed(result.scalars().all()))

    async def resolve_knowledge_base_ids(
        self,
        db: AsyncSession,
        *,
        agent_id: str,
        requested_knowledge_base_ids: list[str],
        current_user: User,
    ) -> list[str]:
        accessible_ids = await get_accessible_knowledge_base_ids(db, current_user)

        if requested_knowledge_base_ids:
            result = await db.execute(
                select(KnowledgeBase.id).where(KnowledgeBase.id.in_(requested_knowledge_base_ids))
            )
            found_ids = set(result.scalars().all())
            missing_ids = [item for item in requested_knowledge_base_ids if item not in found_ids]
            if missing_ids:
                raise AppException(
                    f"知识库不存在: {', '.join(missing_ids)}",
                    code=404303,
                    status_code=404,
                )
            denied_ids = [
                item for item in requested_knowledge_base_ids if accessible_ids is not None and item not in accessible_ids
            ]
            if denied_ids:
                raise AppException(
                    f"没有访问知识库的权限: {', '.join(denied_ids)}",
                    code=403303,
                    status_code=403,
                )
            return requested_knowledge_base_ids

        bound_result = await db.execute(
            select(AgentKnowledgeBase.knowledge_base_id).where(AgentKnowledgeBase.agent_id == agent_id)
        )
        bound_ids = list(bound_result.scalars().all())
        if bound_ids:
            return [item for item in bound_ids if accessible_ids is None or item in accessible_ids]

        all_result = await db.execute(select(KnowledgeBase.id).order_by(KnowledgeBase.updated_at.desc()))
        all_ids = list(all_result.scalars().all())
        return [item for item in all_ids if accessible_ids is None or item in accessible_ids]

    async def retrieve_sources(
        self,
        db: AsyncSession,
        *,
        knowledge_base_ids: list[str],
        query: str,
        top_k: int,
    ) -> list[dict[str, Any]]:
        results: list[KnowledgeSearchResult] = []
        for knowledge_base_id in knowledge_base_ids:
            results.extend(
                await search_knowledge_base(
                    db,
                    knowledge_base_id=knowledge_base_id,
                    query=query,
                    top_k=top_k,
                )
            )

        results.sort(key=lambda item: item.score, reverse=True)
        return [serialize_source(item) for item in results[:top_k]]

    async def mark_agent_run_failed(
        self,
        db: AsyncSession,
        *,
        agent_run_id: str,
        started_at: float,
        error_message: str,
    ) -> None:
        result = await db.execute(select(AgentRun).where(AgentRun.id == agent_run_id))
        agent_run = result.scalar_one_or_none()
        if agent_run is None:
            return

        agent_run.status = "failed"
        agent_run.duration_ms = int((time.perf_counter() - started_at) * 1000)
        agent_run.error_message = error_message[:2000]
        agent_run.completed_at = utc_now()
        await db.commit()

    def build_langgraph_messages(
        self,
        *,
        history: list[ChatMessage],
        user_question: str,
    ) -> list[BaseMessage]:
        messages: list[BaseMessage] = []
        for message in history:
            if message.role == "user":
                messages.append(HumanMessage(content=message.content))
            elif message.role == "assistant":
                messages.append(AIMessage(content=message.content))

        messages.append(HumanMessage(content=user_question))
        return messages

    def build_langgraph_messages_from_context(self, context_messages: list[dict[str, str]]) -> tuple[str, list[BaseMessage]]:
        """Convert assembled OpenAI-style messages to a LangGraph prompt and message list."""
        prompt = ""
        messages: list[BaseMessage] = []
        for item in context_messages:
            role = item.get("role")
            content = item.get("content") or ""
            if role == "system":
                prompt = content
            elif role == "assistant":
                messages.append(AIMessage(content=content))
            elif role == "tool":
                messages.append(HumanMessage(content=f"[tool]\n{content}"))
            else:
                messages.append(HumanMessage(content=content))
        return prompt, messages

    async def update_context_memory_after_turn(
        self,
        db: AsyncSession,
        *,
        settings,
        session: ChatSession,
        current_user: User,
        history: list[ChatMessage],
        user_content: str,
        source_message_id: str | None = None,
    ) -> dict[str, Any]:
        """Update session summary and long-term memory after a successful Agent turn."""
        update: dict[str, Any] = {
            "summary_updated": False,
            "saved_memory_ids": [],
            "pending_memory_ids": [],
            "merged_memory_ids": [],
            "rejected": [],
            "candidates": [],
            "recent_question_memory_id": None,
        }
        if not settings.context_engineering_enabled:
            return update
        try:
            if summary_service.should_refresh_summary(
                total_message_count=len(history),
                threshold=min(settings.session_summary_threshold, settings.recent_message_limit + 2),
            ) or session.summary:
                session.summary = summary_service.build_summary(
                    existing_summary=session.summary,
                    messages=history,
                    max_chars=2000,
                )
                session.summary_updated_at = utc_now()
                update["summary_updated"] = True
            if settings.memory_enabled:
                memory_report = await memory_writer.write_from_user_message_with_report(
                    db,
                    user_id=current_user.id,
                    session_id=session.id,
                    content=user_content,
                    source_message_id=source_message_id,
                )
                update["saved_memory_ids"] = memory_report.saved_memory_ids
                update["pending_memory_ids"] = memory_report.pending_memory_ids
                update["merged_memory_ids"] = memory_report.merged_memory_ids
                update["rejected"] = memory_report.rejected
                update["candidates"] = memory_report.candidates
                recent_question_memory = await memory_writer.write_recent_question_memory(
                    db,
                    user_id=current_user.id,
                    session_id=session.id,
                    content=user_content,
                )
                if recent_question_memory is not None:
                    update["recent_question_memory_id"] = recent_question_memory.memory_id
        except Exception as exc:
            logger.exception("context memory update failed session_id=%s", session.id)
            update["error"] = str(exc)
        return update


def build_system_prompt(agent: Agent) -> str:
    base_prompt = agent.system_prompt.strip() or "你是企业知识问答 Agent。"
    return "\n".join(
        [
            base_prompt,
            "你必须先调用 knowledge_retrieve 工具检索企业知识库，再基于工具返回的参考资料回答。",
            "如果参考资料不足以回答问题，请明确说明无法从当前知识库确认。",
            "回答要简洁、专业，并在需要时提及来源文件名。",
        ]
    )


def chat_message_to_context_message(message: ChatMessage) -> Message:
    return Message(
        role=message.role,  # type: ignore[arg-type]
        content=message.content,
        metadata=message.message_metadata,
        created_at=message.created_at,
    )


def format_sources_for_prompt(sources: list[dict[str, Any]]) -> str:
    if not sources:
        return "未检索到相关资料。"

    parts = []
    for index, source in enumerate(sources, 1):
        parts.append(
            "\n".join(
                [
                    f"[{index}] 来源: {source['file_name']}",
                    f"相似度: {source['score']}",
                    f"内容: {source['content']}",
                ]
            )
        )
    return "\n\n".join(parts)


def serialize_source(result: KnowledgeSearchResult) -> dict[str, Any]:
    return {
        "chunk_id": result.chunk_id,
        "document_id": result.document_id,
        "file_name": result.file_name,
        "content": result.content,
        "score": result.score,
        "metadata": result.metadata,
    }


def serialize_message(message: ChatMessage) -> dict[str, Any]:
    return {
        "id": message.id,
        "session_id": message.session_id,
        "role": message.role,
        "content": message.content,
        "message_metadata": message.message_metadata,
        "created_at": message.created_at.isoformat(),
    }


def get_model_config(agent: Agent, key: str) -> Any:
    value = agent.model_config.get(key)
    return value if value not in ("", None) else None


def build_session_title(content: str) -> str:
    compact = " ".join(content.strip().split())
    if not compact:
        return "新会话"
    return compact[:32]


def has_tool_call(message: BaseMessage) -> bool:
    tool_calls = getattr(message, "tool_calls", None)
    tool_call_chunks = getattr(message, "tool_call_chunks", None)
    return bool(tool_calls or tool_call_chunks)


def extract_message_text(message: BaseMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    return ""


agent_runtime_service = AgentRuntimeService()
