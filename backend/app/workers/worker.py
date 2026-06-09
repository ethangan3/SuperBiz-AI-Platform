from __future__ import annotations

from backend.app.core.config import get_settings
from backend.app.services.task_queue import redis_settings_from_url
from backend.app.workers.jobs import (
    run_aiops_diagnosis_job,
    run_agent_evaluation_job,
    run_document_index_job,
    run_rag_evaluation_job,
    sync_mcp_server_tools_job,
)


class WorkerSettings:
    functions = [
        run_document_index_job,
        run_rag_evaluation_job,
        run_agent_evaluation_job,
        run_aiops_diagnosis_job,
        sync_mcp_server_tools_job,
    ]
    redis_settings = redis_settings_from_url(get_settings().redis_url)
    job_timeout = 900
    max_jobs = 4
    keep_result = 3600
    health_check_interval = 60
