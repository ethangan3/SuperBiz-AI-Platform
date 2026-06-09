from __future__ import annotations

from pydantic import BaseModel, Field


class ContextPolicyDecision(BaseModel):
    """Routing decision for context and memory retrieval before assembly."""

    intent: str
    memory_query: str
    memory_types: list[str] | None = None
    memory_top_k: int
    use_recent_messages: bool = True
    use_session_summary: bool = True
    use_task_state: bool = True
    reason: str
    priority_order: list[str] = Field(default_factory=list)


class ContextPolicy:
    """Small rule-based context router for v2 context engineering."""

    def decide(self, query: str, *, default_top_k: int = 5) -> ContextPolicyDecision:
        """Classify a user query and choose memory retrieval options."""
        compact = " ".join(query.strip().split())
        lowered = compact.lower()
        if is_recent_recall_query(compact, lowered):
            return ContextPolicyDecision(
                intent="recent_recall",
                memory_query="Recent previous user questions 用户 最近 刚才 上次 之前 问题 询问 聊天",
                memory_types=["episodic"],
                memory_top_k=max(default_top_k, 5),
                reason="query asks about previous or recent conversation",
                priority_order=["episodic_memory", "recent_messages", "session_summary"],
            )
        if is_preference_query(compact, lowered):
            return ContextPolicyDecision(
                intent="preference_recall",
                memory_query=f"{compact} 用户 偏好 回答方式 输出要求 约束",
                memory_types=["preference", "constraint"],
                memory_top_k=default_top_k,
                reason="query asks about user preferences or constraints",
                priority_order=["preference_memory", "constraint_memory", "recent_messages"],
            )
        if is_profile_query(compact, lowered):
            return ContextPolicyDecision(
                intent="profile_recall",
                memory_query=f"{compact} 用户 项目 背景 系统 信息",
                memory_types=["profile", "knowledge"],
                memory_top_k=default_top_k,
                reason="query asks about user/project background",
                priority_order=["profile_memory", "knowledge_memory", "session_summary"],
            )
        if is_task_resume_query(compact, lowered):
            return ContextPolicyDecision(
                intent="task_resume",
                memory_query=f"{compact} 当前任务 继续 诊断 证据 步骤",
                memory_types=["task_state", "episodic", "knowledge"],
                memory_top_k=default_top_k,
                reason="query asks to continue or inspect an active task",
                priority_order=["task_state", "episodic_memory", "tool_results", "recent_messages"],
            )
        return ContextPolicyDecision(
            intent="knowledge_query",
            memory_query=f"{compact} 用户偏好 项目背景 操作约束",
            memory_types=["preference", "profile", "constraint", "knowledge"],
            memory_top_k=default_top_k,
            reason="default enterprise QA context policy",
            priority_order=["task_state", "preference_memory", "constraint_memory", "knowledge_docs", "recent_messages"],
        )


def is_recent_recall_query(query: str, lowered: str) -> bool:
    """Return true when the user is asking what happened in a previous turn."""
    english = any(
        phrase in lowered
        for phrase in (
            "what did i ask",
            "what was my question",
            "last question",
            "previous question",
            "what did we talk about",
        )
    )
    chinese_time = any(keyword in query for keyword in ("刚才", "刚刚", "上次", "之前", "前面", "前一个"))
    chinese_action = any(keyword in query for keyword in ("问", "询问", "聊", "说", "讨论"))
    return english or (chinese_time and chinese_action)


def is_preference_query(query: str, lowered: str) -> bool:
    """Return true when the user asks about preferences or constraints."""
    return any(keyword in query for keyword in ("偏好", "喜欢", "回答方式", "输出要求", "约束", "不能做", "不要做")) or any(
        phrase in lowered for phrase in ("my preference", "how do i prefer", "constraint")
    )


def is_profile_query(query: str, lowered: str) -> bool:
    """Return true when the user asks about saved profile or project background."""
    return any(keyword in query for keyword in ("我是谁", "我的背景", "这个项目", "项目背景", "系统背景")) or any(
        phrase in lowered for phrase in ("who am i", "this project", "project background")
    )


def is_task_resume_query(query: str, lowered: str) -> bool:
    """Return true when the user wants to resume an active workflow."""
    return any(keyword in query for keyword in ("继续", "恢复", "刚才的诊断", "上一步", "任务状态", "查到了哪些证据")) or any(
        phrase in lowered for phrase in ("continue", "resume", "active task", "diagnosis")
    )


context_policy = ContextPolicy()
