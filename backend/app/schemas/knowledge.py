from datetime import datetime

from pydantic import BaseModel, Field


class KnowledgeBaseCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = None
    visibility: str = Field(default="private", pattern="^(private|team|public)$")


class KnowledgeBaseUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = None
    visibility: str | None = Field(default=None, pattern="^(private|team|public)$")


class KnowledgeBaseItem(BaseModel):
    id: str
    name: str
    description: str | None
    visibility: str
    owner_id: str
    current_access_level: str | None = None
    can_view: bool = False
    can_edit: bool = False
    can_manage_permissions: bool = False
    document_count: int = 0
    top_k: int = 5
    chunk_size: int = 800
    chunk_overlap: int = 100
    reranker_enabled: bool = True
    reranker_provider: str = "local"
    embedding_provider: str = "local"
    embedding_model: str = "local-hashing"
    created_at: datetime
    updated_at: datetime


class DocumentItem(BaseModel):
    id: str
    knowledge_base_id: str
    file_name: str
    file_type: str
    file_size: int
    source_key: str
    version: int
    is_latest: bool
    version_note: str | None = None
    supersedes_document_id: str | None = None
    parse_status: str
    index_status: str
    chunk_count: int = 0
    uploaded_by: str
    created_at: datetime
    updated_at: datetime


class TaskItem(BaseModel):
    id: str
    task_type: str
    status: str
    progress: int
    title: str
    result: dict | None = None
    error_message: str | None = None
    worker_job_id: str | None = None
    created_at: datetime
    queued_at: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    cancel_requested_at: datetime | None = None


class DocumentUploadResult(BaseModel):
    document: DocumentItem
    task: TaskItem


class DocumentBatchUploadItem(BaseModel):
    file_name: str
    document: DocumentItem | None = None
    task: TaskItem | None = None
    error: str | None = None


class DocumentBatchUploadResult(BaseModel):
    items: list[DocumentBatchUploadItem] = Field(default_factory=list)


class RetrievalTestRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    top_k: int | None = Field(default=None, ge=1, le=20)


class RetrievalResultItem(BaseModel):
    chunk_id: str
    document_id: str
    file_name: str
    content: str
    score: float
    metadata: dict = Field(default_factory=dict)


class KnowledgeBasePermissionItem(BaseModel):
    id: str
    knowledge_base_id: str
    subject_type: str
    subject_id: str
    access_level: str
    created_at: datetime
    updated_at: datetime


class KnowledgeBasePermissionInput(BaseModel):
    subject_type: str = Field(pattern="^(user|role|department)$")
    subject_id: str = Field(min_length=1, max_length=128)
    access_level: str = Field(pattern="^(viewer|editor|owner)$")


class KnowledgeBasePermissionsUpdateRequest(BaseModel):
    permissions: list[KnowledgeBasePermissionInput] = Field(default_factory=list)


class RetrievalConfigItem(BaseModel):
    top_k: int
    chunk_size: int
    chunk_overlap: int
    reranker_enabled: bool
    reranker_provider: str
    embedding_provider: str
    embedding_model: str


class RetrievalConfigUpdateRequest(BaseModel):
    top_k: int | None = Field(default=None, ge=1, le=20)
    chunk_size: int | None = Field(default=None, ge=100, le=8000)
    chunk_overlap: int | None = Field(default=None, ge=0, le=2000)
    reranker_enabled: bool | None = None
    reranker_provider: str | None = Field(default=None, pattern="^(local|dashscope)$")
    embedding_provider: str | None = Field(default=None, pattern="^(local|dashscope)$")
    embedding_model: str | None = Field(default=None, max_length=128)


class RagEvalSetCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = None


class RagEvalSetItem(BaseModel):
    id: str
    knowledge_base_id: str
    name: str
    description: str | None
    case_count: int = 0
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class RagEvalCaseCreateRequest(BaseModel):
    question: str = Field(min_length=1)
    expected_answer: str | None = None
    expected_sources: list[str] = Field(default_factory=list)
    should_answer: bool = True
    tags: list[str] = Field(default_factory=list)


class RagEvalCaseItem(BaseModel):
    id: str
    eval_set_id: str
    question: str
    expected_answer: str | None
    expected_sources: list[str]
    should_answer: bool
    tags: list[str]
    created_at: datetime
    updated_at: datetime


class RagEvalRunCreateRequest(BaseModel):
    top_k: int | None = Field(default=None, ge=1, le=20)


class RagEvalResultItem(BaseModel):
    id: str
    run_id: str
    case_id: str
    question: str
    retrieved_sources: list[dict]
    answer: str | None
    metrics: dict
    passed: bool
    created_at: datetime


class RagEvalRunItem(BaseModel):
    id: str
    eval_set_id: str
    knowledge_base_id: str
    task_id: str | None
    status: str
    metrics: dict
    created_by: str | None
    created_at: datetime
    completed_at: datetime | None
    results: list[RagEvalResultItem] = Field(default_factory=list)
