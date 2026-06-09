import { request, type PageResponse } from './http'

export interface AgentRunItem {
  id: string
  agent_id: string
  user_id: string | null
  session_id: string | null
  status: string
  input_summary: string
  output_summary: string | null
  model: string | null
  prompt_version_id: string | null
  source_count: number
  duration_ms: number | null
  input_tokens: number
  output_tokens: number
  total_tokens: number
  estimated_cost: number
  tool_call_count: number
  error_message: string | null
  run_metadata: Record<string, unknown>
  created_at: string
  completed_at: string | null
}

export interface AgentBindingItem {
  id: string
  name: string
  description: string | null
  visibility?: string
  status?: string
}

export interface AgentListItem {
  id: string
  code: string
  name: string
  description: string | null
  status: string
  lifecycle_status: string
  model_config: Record<string, unknown>
  knowledge_base_count: number
  tool_count: number
  run_count: number
  last_run_at: string | null
  created_at: string
  updated_at: string
}

export interface AgentDetail extends AgentListItem {
  system_prompt: string
  knowledge_bases: AgentBindingItem[]
  tools: AgentBindingItem[]
  recent_runs: AgentRunItem[]
}

export interface AgentUpdatePayload {
  name?: string
  description?: string | null
  system_prompt?: string
  model_config?: Record<string, unknown>
  change_note?: string | null
}

export interface AgentPromptVersionItem {
  id: string
  agent_id: string
  version: number
  system_prompt: string
  model_config: Record<string, unknown>
  change_note: string | null
  created_by: string | null
  created_at: string
}

export interface AgentAnalyticsItem {
  total_runs: number
  success_runs: number
  failed_runs: number
  success_rate: number
  failure_rate: number
  avg_duration_ms: number | null
  p95_duration_ms: number | null
  total_input_tokens: number
  total_output_tokens: number
  total_tokens: number
  estimated_cost: number
  tool_call_count: number
  model_distribution: Record<string, number>
}

export interface AgentEvalSetItem {
  id: string
  agent_id: string
  name: string
  description: string | null
  case_count: number
  created_by: string | null
  created_at: string
  updated_at: string
}

export interface AgentEvalCaseItem {
  id: string
  eval_set_id: string
  input: string
  expected_output: string | null
  expected_sources: string[]
  should_call_tools: boolean
  tags: string[]
  created_at: string
  updated_at: string
}

export interface AgentEvalResultItem {
  id: string
  run_id: string
  case_id: string
  actual_output: string | null
  sources: Record<string, unknown>[]
  tool_calls: Record<string, unknown>[]
  passed: boolean
  score: number
  reason: string | null
  metrics: Record<string, unknown>
  created_at: string
}

export interface AgentEvalRunItem {
  id: string
  eval_set_id: string
  agent_id: string
  status: string
  summary: Record<string, unknown>
  score: number
  task_id: string | null
  created_by: string | null
  created_at: string
  started_at: string | null
  completed_at: string | null
  results: AgentEvalResultItem[]
}

export interface AgentEvalSetPayload {
  name: string
  description?: string | null
}

export interface AgentEvalCasePayload {
  input: string
  expected_output?: string | null
  expected_sources?: string[]
  should_call_tools?: boolean
  tags?: string[]
}

export function listAgents() {
  return request<AgentListItem[]>('/api/agents')
}

export function getAgent(agentId: string) {
  return request<AgentDetail>(`/api/agents/${agentId}`)
}

export function updateAgent(agentId: string, payload: AgentUpdatePayload) {
  return request<AgentDetail>(`/api/agents/${agentId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function updateAgentStatus(agentId: string, status: 'enabled' | 'disabled') {
  return request<AgentDetail>(`/api/agents/${agentId}/status`, {
    method: 'PATCH',
    body: JSON.stringify({ status }),
  })
}

export function updateAgentLifecycle(agentId: string, lifecycleStatus: 'draft' | 'testing' | 'published' | 'disabled') {
  return request<AgentDetail>(`/api/agents/${agentId}/lifecycle`, {
    method: 'PATCH',
    body: JSON.stringify({ lifecycle_status: lifecycleStatus }),
  })
}

export function publishAgent(agentId: string) {
  return request<AgentDetail>(`/api/agents/${agentId}/publish`, { method: 'POST' })
}

export function unpublishAgent(agentId: string) {
  return request<AgentDetail>(`/api/agents/${agentId}/unpublish`, { method: 'POST' })
}

export function archiveAgent(agentId: string) {
  return request<AgentDetail>(`/api/agents/${agentId}/archive`, { method: 'POST' })
}

export function bindAgentKnowledgeBases(agentId: string, knowledgeBaseIds: string[]) {
  return request<AgentDetail>(`/api/agents/${agentId}/knowledge-bases`, {
    method: 'PUT',
    body: JSON.stringify({ knowledge_base_ids: knowledgeBaseIds }),
  })
}

export function bindAgentTools(agentId: string, toolIds: string[]) {
  return request<AgentDetail>(`/api/agents/${agentId}/tools`, {
    method: 'PUT',
    body: JSON.stringify({ tool_ids: toolIds }),
  })
}

export function listAvailableTools() {
  return request<AgentBindingItem[]>('/api/agents/tools')
}

export function listAgentRuns(agentId: string, params: { limit?: number; status?: string } = {}) {
  const search = new URLSearchParams()
  if (params.limit) {
    search.set('limit', String(params.limit))
  }
  if (params.status) {
    search.set('status', params.status)
  }
  const suffix = search.toString() ? `?${search.toString()}` : ''
  return request<AgentRunItem[]>(`/api/agents/${agentId}/runs${suffix}`)
}

export function listAgentRunsPage(
  agentId: string,
  params: { page?: number; page_size?: number; status?: string } = {},
) {
  const search = new URLSearchParams()
  search.set('paged', 'true')
  search.set('page', String(params.page ?? 1))
  search.set('page_size', String(params.page_size ?? 20))
  if (params.status) {
    search.set('status', params.status)
  }
  return request<PageResponse<AgentRunItem>>(`/api/agents/${agentId}/runs?${search.toString()}`)
}

export function getAgentAnalytics(agentId: string) {
  return request<AgentAnalyticsItem>(`/api/agents/${agentId}/analytics`)
}

export function listAgentPromptVersions(agentId: string) {
  return request<AgentPromptVersionItem[]>(`/api/agents/${agentId}/prompt-versions`)
}

export function getAgentPromptVersion(agentId: string, versionId: string) {
  return request<AgentPromptVersionItem>(`/api/agents/${agentId}/prompt-versions/${versionId}`)
}

export function rollbackAgentPromptVersion(agentId: string, versionId: string) {
  return request<AgentDetail>(`/api/agents/${agentId}/prompt-versions/${versionId}/rollback`, {
    method: 'POST',
  })
}

export function listAgentEvalSets(agentId: string) {
  return request<AgentEvalSetItem[]>(`/api/agents/${agentId}/eval-sets`)
}

export function createAgentEvalSet(agentId: string, payload: AgentEvalSetPayload) {
  return request<AgentEvalSetItem>(`/api/agents/${agentId}/eval-sets`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function listAgentEvalCases(agentId: string, evalSetId: string) {
  return request<AgentEvalCaseItem[]>(`/api/agents/${agentId}/eval-sets/${evalSetId}/cases`)
}

export function createAgentEvalCase(agentId: string, evalSetId: string, payload: AgentEvalCasePayload) {
  return request<AgentEvalCaseItem>(`/api/agents/${agentId}/eval-sets/${evalSetId}/cases`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function runAgentEvalSet(agentId: string, evalSetId: string, topK = 5) {
  return request<AgentEvalRunItem>(`/api/agents/${agentId}/eval-sets/${evalSetId}/runs`, {
    method: 'POST',
    body: JSON.stringify({ top_k: topK }),
  })
}

export function getAgentEvalRun(agentId: string, runId: string) {
  return request<AgentEvalRunItem>(`/api/agents/${agentId}/eval-runs/${runId}`)
}
