import { request, type PageResponse } from './http'

export interface MCPServerItem {
  id: string
  name: string
  address: string
  transport: string
  description: string | null
  status: string
  connection_config: Record<string, unknown>
  last_connected_at: string | null
  last_error: string | null
  created_by: string | null
  created_at: string
  updated_at: string
}

export interface MCPServerPayload {
  name: string
  address: string
  transport: string
  description?: string | null
  connection_config?: Record<string, unknown>
}

export interface MCPHealthCheckResult {
  status: string
  tool_count: number
  tools: string[]
  error_message: string | null
}

export interface SyncToolsResult {
  server_id: string
  synced_count: number
  disabled_count: number
  tools: string[]
}

export interface AsyncTaskResult {
  id: string
  source: string
  status: string
  message: string
}

export interface ToolItem {
  id: string
  server_id: string | null
  server_name: string | null
  name: string
  description: string | null
  schema: Record<string, unknown>
  status: string
  created_at: string
  updated_at: string
}

export interface ToolCallResult {
  tool_id: string
  tool_name: string
  server_name: string | null
  status: string
  duration_ms: number
  result: Record<string, unknown>
}

export interface ToolCallLogItem {
  id: string
  user_id: string | null
  agent_id: string | null
  tool_name: string
  server_name: string | null
  args_summary: Record<string, unknown>
  status: string
  duration_ms: number | null
  error_message: string | null
  created_at: string
}

export function listMCPServers() {
  return request<MCPServerItem[]>('/api/mcp/servers')
}

export function createMCPServer(payload: MCPServerPayload) {
  return request<MCPServerItem>('/api/mcp/servers', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function updateMCPServer(serverId: string, payload: Partial<MCPServerPayload> & { status?: string }) {
  return request<MCPServerItem>(`/api/mcp/servers/${serverId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function healthCheckMCPServer(serverId: string) {
  return request<MCPHealthCheckResult>(`/api/mcp/servers/${serverId}/health-check`, {
    method: 'POST',
  })
}

export function syncMCPServerTools(serverId: string) {
  return request<SyncToolsResult>(`/api/mcp/servers/${serverId}/sync-tools`, {
    method: 'POST',
  })
}

export function syncMCPServerToolsAsync(serverId: string) {
  return request<AsyncTaskResult>(`/api/mcp/servers/${serverId}/sync-tools/async`, {
    method: 'POST',
  })
}

export function listMCPTools(params?: { server_id?: string; status?: string }) {
  const search = new URLSearchParams()
  if (params?.server_id) {
    search.set('server_id', params.server_id)
  }
  if (params?.status) {
    search.set('status', params.status)
  }
  const suffix = search.toString() ? `?${search.toString()}` : ''
  return request<ToolItem[]>(`/api/mcp/tools${suffix}`)
}

export function testCallTool(toolId: string, argumentsPayload: Record<string, unknown>) {
  return request<ToolCallResult>(`/api/mcp/tools/${toolId}/test-call`, {
    method: 'POST',
    body: JSON.stringify({ arguments: argumentsPayload }),
  })
}

export function listToolCallLogs(limit = 100) {
  return request<ToolCallLogItem[]>(`/api/mcp/tool-call-logs?limit=${limit}`)
}

export function listToolCallLogsPage(
  params: { page?: number; page_size?: number; status?: string; tool_name?: string; server_name?: string } = {},
) {
  const search = new URLSearchParams()
  search.set('paged', 'true')
  search.set('page', String(params.page ?? 1))
  search.set('page_size', String(params.page_size ?? 20))
  if (params.status) {
    search.set('status', params.status)
  }
  if (params.tool_name) {
    search.set('tool_name', params.tool_name)
  }
  if (params.server_name) {
    search.set('server_name', params.server_name)
  }
  return request<PageResponse<ToolCallLogItem>>(`/api/mcp/tool-call-logs?${search.toString()}`)
}
