from types import SimpleNamespace

import pytest

from backend.app.api import knowledge


class DummyDb:
    def __init__(self) -> None:
        self.commit_count = 0

    async def commit(self) -> None:
        self.commit_count += 1


@pytest.mark.asyncio
async def test_enqueue_index_task_marks_document_task_queued(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[dict] = []

    async def fake_enqueue_document_index(document_id: str, task_id: str) -> str:
        assert document_id == "document-1"
        assert task_id == "task-1"
        return "job-1"

    async def fake_write_task_event(db: DummyDb, **kwargs) -> None:
        events.append(kwargs)

    monkeypatch.setattr(knowledge, "enqueue_document_index", fake_enqueue_document_index)
    monkeypatch.setattr(knowledge, "write_task_event", fake_write_task_event)

    db = DummyDb()
    task = SimpleNamespace(id="task-1", status="pending", queued_at=None, worker_job_id=None)
    document = SimpleNamespace(id="document-1")

    await knowledge.enqueue_index_task(db, task=task, document=document)

    assert task.status == "queued"
    assert task.worker_job_id == "job-1"
    assert task.queued_at is not None
    assert db.commit_count == 1
    assert events[0]["event_type"] == "queued"
