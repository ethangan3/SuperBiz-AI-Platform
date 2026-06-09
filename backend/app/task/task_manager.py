from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models import AgentTaskState
from backend.app.task.task_state import TaskState, TaskStateCreateRequest, TaskStep, ToolResultRef


ACTIVE_STATUSES = {"created", "running", "waiting_user"}


def utc_now() -> datetime:
    return datetime.now(UTC)


def row_to_task_state(row: AgentTaskState) -> TaskState:
    return TaskState(
        task_id=row.id,
        user_id=row.user_id,
        session_id=row.session_id,
        task_type=row.task_type,
        status=row.status,  # type: ignore[arg-type]
        slots=row.slots,
        steps=[TaskStep(**item) for item in row.steps],
        tool_results=[ToolResultRef(**item) for item in row.tool_results],
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


class TaskManager:
    """Manage lightweight Agent task state for long-running workflows."""

    async def create_task(self, db: AsyncSession, *, user_id: str, payload: TaskStateCreateRequest) -> TaskState:
        """Create a new Agent task state."""
        now = utc_now()
        row = AgentTaskState(
            id=str(uuid4()),
            user_id=user_id,
            session_id=payload.session_id,
            task_type=payload.task_type,
            status="created",
            slots=payload.slots,
            steps=[],
            tool_results=[],
            created_at=now,
            updated_at=now,
        )
        db.add(row)
        await db.flush()
        return row_to_task_state(row)

    async def get_task(self, db: AsyncSession, *, task_id: str, user_id: str) -> TaskState | None:
        """Get one task state by id and user."""
        result = await db.execute(
            select(AgentTaskState).where(AgentTaskState.id == task_id, AgentTaskState.user_id == user_id)
        )
        row = result.scalar_one_or_none()
        return row_to_task_state(row) if row is not None else None

    async def get_active_task_by_session(
        self,
        db: AsyncSession,
        *,
        session_id: str,
        user_id: str,
    ) -> TaskState | None:
        """Return latest active task for a chat session."""
        result = await db.execute(
            select(AgentTaskState)
            .where(
                AgentTaskState.session_id == session_id,
                AgentTaskState.user_id == user_id,
                AgentTaskState.status.in_(ACTIVE_STATUSES),
            )
            .order_by(AgentTaskState.updated_at.desc())
            .limit(1)
        )
        row = result.scalar_one_or_none()
        return row_to_task_state(row) if row is not None else None

    async def update_slots(self, db: AsyncSession, *, task_id: str, user_id: str, slots: dict) -> TaskState | None:
        """Merge slot updates into a task."""
        row = await self._get_row(db, task_id=task_id, user_id=user_id)
        if row is None:
            return None
        row.slots = {**row.slots, **slots}
        row.updated_at = utc_now()
        await db.flush()
        return row_to_task_state(row)

    async def add_step(self, db: AsyncSession, *, task_id: str, user_id: str, step: TaskStep) -> TaskState | None:
        """Append a step to a task."""
        row = await self._get_row(db, task_id=task_id, user_id=user_id)
        if row is None:
            return None
        row.steps = [*row.steps, step.model_dump(mode="json")]
        row.updated_at = utc_now()
        await db.flush()
        return row_to_task_state(row)

    async def update_step_status(
        self,
        db: AsyncSession,
        *,
        task_id: str,
        user_id: str,
        step_name: str,
        status: str,
        error: str | None = None,
    ) -> TaskState | None:
        """Update a step status by name."""
        row = await self._get_row(db, task_id=task_id, user_id=user_id)
        if row is None:
            return None
        steps = []
        for item in row.steps:
            if item.get("name") == step_name:
                item = {**item, "status": status, "error": error, "finished_at": utc_now().isoformat()}
            steps.append(item)
        row.steps = steps
        row.updated_at = utc_now()
        await db.flush()
        return row_to_task_state(row)

    async def attach_tool_result(
        self,
        db: AsyncSession,
        *,
        task_id: str,
        user_id: str,
        tool_result: ToolResultRef,
    ) -> TaskState | None:
        """Attach a compressed tool result reference to a task."""
        row = await self._get_row(db, task_id=task_id, user_id=user_id)
        if row is None:
            return None
        row.tool_results = [*row.tool_results, tool_result.model_dump(mode="json")]
        row.updated_at = utc_now()
        await db.flush()
        return row_to_task_state(row)

    async def complete_task(self, db: AsyncSession, *, task_id: str, user_id: str) -> TaskState | None:
        """Mark a task completed."""
        return await self._set_status(db, task_id=task_id, user_id=user_id, status="completed")

    async def fail_task(self, db: AsyncSession, *, task_id: str, user_id: str, error: str) -> TaskState | None:
        """Mark a task failed and record the error in slots."""
        row = await self._get_row(db, task_id=task_id, user_id=user_id)
        if row is None:
            return None
        row.status = "failed"
        row.slots = {**row.slots, "error": error}
        row.updated_at = utc_now()
        await db.flush()
        return row_to_task_state(row)

    async def update_task(
        self,
        db: AsyncSession,
        *,
        task_id: str,
        user_id: str,
        patch: dict,
    ) -> TaskState | None:
        """Patch task state fields exposed through the API."""
        row = await self._get_row(db, task_id=task_id, user_id=user_id)
        if row is None:
            return None
        for key in ("status", "slots", "steps", "tool_results"):
            if key in patch and patch[key] is not None:
                value = patch[key]
                if hasattr(value, "model_dump"):
                    value = value.model_dump(mode="json")
                if isinstance(value, list):
                    value = [item.model_dump(mode="json") if hasattr(item, "model_dump") else item for item in value]
                setattr(row, key, value)
        row.updated_at = utc_now()
        await db.flush()
        return row_to_task_state(row)

    async def _set_status(self, db: AsyncSession, *, task_id: str, user_id: str, status: str) -> TaskState | None:
        row = await self._get_row(db, task_id=task_id, user_id=user_id)
        if row is None:
            return None
        row.status = status
        row.updated_at = utc_now()
        await db.flush()
        return row_to_task_state(row)

    async def _get_row(self, db: AsyncSession, *, task_id: str, user_id: str) -> AgentTaskState | None:
        result = await db.execute(
            select(AgentTaskState).where(AgentTaskState.id == task_id, AgentTaskState.user_id == user_id)
        )
        return result.scalar_one_or_none()


task_manager = TaskManager()
