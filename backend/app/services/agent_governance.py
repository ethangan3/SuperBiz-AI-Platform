from __future__ import annotations

from datetime import UTC, datetime
import math
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import get_settings
from backend.app.models import Agent, AgentPromptVersion, AgentRun


def utc_now() -> datetime:
    return datetime.now(UTC)


def estimate_token_count(text: str) -> int:
    """Estimate token count with a conservative character fallback."""
    if not text:
        return 0
    ascii_chars = sum(1 for char in text if ord(char) < 128)
    non_ascii_chars = len(text) - ascii_chars
    return max(1, math.ceil(ascii_chars / 4 + non_ascii_chars / 2))


def estimate_messages_tokens(messages: list[Any], *, prompt: str = "") -> int:
    """Estimate token count for LangChain/OpenAI-style messages."""
    total = estimate_token_count(prompt)
    for message in messages:
        content = getattr(message, "content", None)
        if content is None and isinstance(message, dict):
            content = message.get("content")
        if isinstance(content, str):
            total += estimate_token_count(content)
        elif isinstance(content, list):
            total += estimate_token_count(" ".join(str(item) for item in content))
        elif content is not None:
            total += estimate_token_count(str(content))
    return total


def estimate_llm_cost(input_tokens: int, output_tokens: int) -> float:
    """Estimate LLM cost from configurable per-1k-token prices."""
    settings = get_settings()
    return round(
        input_tokens / 1000 * settings.llm_input_price_per_1k_tokens
        + output_tokens / 1000 * settings.llm_output_price_per_1k_tokens,
        8,
    )


async def get_latest_prompt_version(db: AsyncSession, agent_id: str) -> AgentPromptVersion | None:
    """Return latest prompt version for an Agent."""
    result = await db.execute(
        select(AgentPromptVersion)
        .where(AgentPromptVersion.agent_id == agent_id)
        .order_by(AgentPromptVersion.version.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def get_next_prompt_version(db: AsyncSession, agent_id: str) -> int:
    """Return next prompt version number for an Agent."""
    result = await db.execute(
        select(func.max(AgentPromptVersion.version)).where(AgentPromptVersion.agent_id == agent_id)
    )
    return int(result.scalar_one() or 0) + 1


async def create_prompt_version(
    db: AsyncSession,
    agent: Agent,
    *,
    created_by: str | None = None,
    change_note: str | None = None,
) -> AgentPromptVersion:
    """Persist a version snapshot of an Agent prompt and model config."""
    version = AgentPromptVersion(
        agent_id=agent.id,
        version=await get_next_prompt_version(db, agent.id),
        system_prompt=agent.system_prompt,
        model_config=agent.model_config,
        change_note=change_note,
        created_by=created_by,
        created_at=utc_now(),
    )
    db.add(version)
    await db.flush()
    return version


async def ensure_prompt_version(db: AsyncSession, agent: Agent) -> AgentPromptVersion:
    """Ensure an Agent has at least one prompt version."""
    latest = await get_latest_prompt_version(db, agent.id)
    if latest is not None:
        return latest
    return await create_prompt_version(db, agent, change_note="Initial prompt snapshot")


def build_agent_run_analytics(runs: list[AgentRun]) -> dict[str, Any]:
    """Aggregate AgentRun rows into dashboard-friendly analytics."""
    total_runs = len(runs)
    success_runs = sum(1 for run in runs if run.status == "success")
    failed_runs = sum(1 for run in runs if run.status == "failed")
    durations = sorted(run.duration_ms for run in runs if run.duration_ms is not None)
    p95_duration = durations[min(len(durations) - 1, math.ceil(len(durations) * 0.95) - 1)] if durations else None
    avg_duration = round(sum(durations) / len(durations), 2) if durations else None
    model_distribution: dict[str, int] = {}
    for run in runs:
        model = run.model or "unknown"
        model_distribution[model] = model_distribution.get(model, 0) + 1
    return {
        "total_runs": total_runs,
        "success_runs": success_runs,
        "failed_runs": failed_runs,
        "success_rate": round(success_runs / total_runs, 4) if total_runs else 0,
        "failure_rate": round(failed_runs / total_runs, 4) if total_runs else 0,
        "avg_duration_ms": avg_duration,
        "p95_duration_ms": p95_duration,
        "total_input_tokens": sum(run.input_tokens for run in runs),
        "total_output_tokens": sum(run.output_tokens for run in runs),
        "total_tokens": sum(run.total_tokens for run in runs),
        "estimated_cost": round(sum(run.estimated_cost for run in runs), 8),
        "tool_call_count": sum(run.tool_call_count for run in runs),
        "model_distribution": model_distribution,
    }
