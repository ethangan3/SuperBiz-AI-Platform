import { request, type PageResponse } from './http'

export interface KnowledgeBaseItem {
  id: string
  name: string
  description: string | null
  visibility: string
  owner_id: string
  current_access_level: string | null
  can_view: boolean
  can_edit: boolean
  can_manage_permissions: boolean
  document_count: number
  top_k: number
  chunk_size: number
  chunk_overlap: number
  reranker_enabled: boolean
  reranker_provider: string
  embedding_provider: string
  embedding_model: string
  created_at: string
  updated_at: string
}

export interface KnowledgeBasePayload {
  name: string
  description?: string | null
  visibility: string
}

export interface DocumentItem {
  id: string
  knowledge_base_id: string
  file_name: string
  file_type: string
  file_size: number
  source_key: string
  version: number
  is_latest: boolean
  version_note: string | null
  supersedes_document_id: string | null
  parse_status: string
  index_status: string
  chunk_count: number
  uploaded_by: string
  created_at: string
  updated_at: string
}

export interface TaskItem {
  id: string
  task_type: string
  status: string
  progress: number
  title: string
  result: Record<string, unknown> | null
  error_message: string | null
  created_at: string
  started_at: string | null
  completed_at: string | null
}

export interface DocumentUploadResult {
  document: DocumentItem
  task: TaskItem
}

export interface DocumentBatchUploadItem {
  file_name: string
  document: DocumentItem | null
  task: TaskItem | null
  error: string | null
}

export interface DocumentBatchUploadResult {
  items: DocumentBatchUploadItem[]
}

export interface RetrievalResultItem {
  chunk_id: string
  document_id: string
  file_name: string
  content: string
  score: number
  metadata: Record<string, unknown>
}

export interface KnowledgeBasePermissionItem {
  id: string
  knowledge_base_id: string
  subject_type: string
  subject_id: string
  access_level: string
  created_at: string
  updated_at: string
}

export interface KnowledgeBasePermissionInput {
  subject_type: string
  subject_id: string
  access_level: string
}

export interface RetrievalConfigItem {
  top_k: number
  chunk_size: number
  chunk_overlap: number
  reranker_enabled: boolean
  reranker_provider: string
  embedding_provider: string
  embedding_model: string
}

export interface RagEvalSetItem {
  id: string
  knowledge_base_id: string
  name: string
  description: string | null
  case_count: number
  created_by: string | null
  created_at: string
  updated_at: string
}

export interface RagEvalCaseItem {
  id: string
  eval_set_id: string
  question: string
  expected_answer: string | null
  expected_sources: string[]
  should_answer: boolean
  tags: string[]
  created_at: string
  updated_at: string
}

export interface RagEvalRunItem {
  id: string
  eval_set_id: string
  knowledge_base_id: string
  task_id: string | null
  status: string
  metrics: Record<string, unknown>
  created_by: string | null
  created_at: string
  completed_at: string | null
  results: Array<{
    id: string
    run_id: string
    case_id: string
    question: string
    retrieved_sources: Record<string, unknown>[]
    answer: string | null
    metrics: Record<string, unknown>
    passed: boolean
    created_at: string
  }>
}

export function listKnowledgeBases() {
  return request<KnowledgeBaseItem[]>('/api/knowledge-bases')
}

export function createKnowledgeBase(payload: KnowledgeBasePayload) {
  return request<KnowledgeBaseItem>('/api/knowledge-bases', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function updateKnowledgeBase(id: string, payload: Partial<KnowledgeBasePayload>) {
  return request<KnowledgeBaseItem>(`/api/knowledge-bases/${id}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function deleteKnowledgeBase(id: string) {
  return request<{ status: string }>(`/api/knowledge-bases/${id}`, {
    method: 'DELETE',
  })
}

export function getKnowledgeBase(id: string) {
  return request<KnowledgeBaseItem>(`/api/knowledge-bases/${id}`)
}

export function listDocuments(knowledgeBaseId: string) {
  return request<DocumentItem[]>(`/api/knowledge-bases/${knowledgeBaseId}/documents`)
}

export function listDocumentsPage(
  knowledgeBaseId: string,
  params: { page?: number; page_size?: number; file_name?: string; index_status?: string } = {},
) {
  const search = new URLSearchParams()
  search.set('paged', 'true')
  search.set('page', String(params.page ?? 1))
  search.set('page_size', String(params.page_size ?? 20))
  if (params.file_name) {
    search.set('file_name', params.file_name)
  }
  if (params.index_status) {
    search.set('index_status', params.index_status)
  }
  return request<PageResponse<DocumentItem>>(`/api/knowledge-bases/${knowledgeBaseId}/documents?${search.toString()}`)
}

export function deleteDocument(knowledgeBaseId: string, documentId: string) {
  return request<{ status: string }>(
    `/api/knowledge-bases/${knowledgeBaseId}/documents/${documentId}`,
    {
      method: 'DELETE',
    },
  )
}

export function reindexDocument(knowledgeBaseId: string, documentId: string) {
  return request<DocumentUploadResult>(
    `/api/knowledge-bases/${knowledgeBaseId}/documents/${documentId}/reindex`,
    {
      method: 'POST',
    },
  )
}

export function listDocumentVersions(knowledgeBaseId: string, documentId: string) {
  return request<DocumentItem[]>(`/api/knowledge-bases/${knowledgeBaseId}/documents/${documentId}/versions`)
}

export function activateDocumentVersion(knowledgeBaseId: string, documentId: string) {
  return request<DocumentItem>(`/api/knowledge-bases/${knowledgeBaseId}/documents/${documentId}/activate`, {
    method: 'POST',
  })
}

export function uploadDocument(knowledgeBaseId: string, file: File) {
  const formData = new FormData()
  formData.append('file', file)
  return request<DocumentUploadResult>(`/api/knowledge-bases/${knowledgeBaseId}/documents`, {
    method: 'POST',
    body: formData,
  })
}

export function uploadDocumentsBatch(knowledgeBaseId: string, files: File[]) {
  const formData = new FormData()
  for (const file of files) {
    formData.append('files', file)
  }
  return request<DocumentBatchUploadResult>(`/api/knowledge-bases/${knowledgeBaseId}/documents/batch`, {
    method: 'POST',
    body: formData,
  })
}

export function uploadDocumentVersion(knowledgeBaseId: string, documentId: string, file: File) {
  const formData = new FormData()
  formData.append('file', file)
  return request<DocumentUploadResult>(`/api/knowledge-bases/${knowledgeBaseId}/documents/${documentId}/versions`, {
    method: 'POST',
    body: formData,
  })
}

export function retrievalTest(knowledgeBaseId: string, query: string, topK?: number) {
  return request<RetrievalResultItem[]>(`/api/knowledge-bases/${knowledgeBaseId}/retrieval-test`, {
    method: 'POST',
    body: JSON.stringify({ query, top_k: topK }),
  })
}

export function listKnowledgeBasePermissions(knowledgeBaseId: string) {
  return request<KnowledgeBasePermissionItem[]>(`/api/knowledge-bases/${knowledgeBaseId}/permissions`)
}

export function updateKnowledgeBasePermissions(knowledgeBaseId: string, permissions: KnowledgeBasePermissionInput[]) {
  return request<KnowledgeBasePermissionItem[]>(`/api/knowledge-bases/${knowledgeBaseId}/permissions`, {
    method: 'PUT',
    body: JSON.stringify({ permissions }),
  })
}

export function getRetrievalConfig(knowledgeBaseId: string) {
  return request<RetrievalConfigItem>(`/api/knowledge-bases/${knowledgeBaseId}/retrieval-config`)
}

export function updateRetrievalConfig(knowledgeBaseId: string, payload: Partial<RetrievalConfigItem>) {
  return request<RetrievalConfigItem>(`/api/knowledge-bases/${knowledgeBaseId}/retrieval-config`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  })
}

export function listEvalSets(knowledgeBaseId: string) {
  return request<RagEvalSetItem[]>(`/api/knowledge-bases/${knowledgeBaseId}/eval-sets`)
}

export function createEvalSet(knowledgeBaseId: string, payload: { name: string; description?: string | null }) {
  return request<RagEvalSetItem>(`/api/knowledge-bases/${knowledgeBaseId}/eval-sets`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function listEvalCases(knowledgeBaseId: string, evalSetId: string) {
  return request<RagEvalCaseItem[]>(`/api/knowledge-bases/${knowledgeBaseId}/eval-sets/${evalSetId}/cases`)
}

export function createEvalCase(
  knowledgeBaseId: string,
  evalSetId: string,
  payload: {
    question: string
    expected_answer?: string | null
    expected_sources?: string[]
    should_answer?: boolean
    tags?: string[]
  },
) {
  return request<RagEvalCaseItem>(`/api/knowledge-bases/${knowledgeBaseId}/eval-sets/${evalSetId}/cases`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function runEvalSet(knowledgeBaseId: string, evalSetId: string, topK?: number) {
  return request<RagEvalRunItem>(`/api/knowledge-bases/${knowledgeBaseId}/eval-sets/${evalSetId}/runs`, {
    method: 'POST',
    body: JSON.stringify({ top_k: topK }),
  })
}

export function getEvalRun(knowledgeBaseId: string, runId: string) {
  return request<RagEvalRunItem>(`/api/knowledge-bases/${knowledgeBaseId}/eval-runs/${runId}`)
}
