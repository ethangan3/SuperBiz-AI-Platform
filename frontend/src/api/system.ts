import { getAccessToken, request, type PageResponse } from './http'

export interface HealthComponent {
  name: string
  status: 'ok' | 'warn' | 'danger' | string
  message: string
  latency_ms: number | null
  detail: Record<string, unknown>
}

export interface SystemHealth {
  status: 'ok' | string
  service: string
  environment: string
  app_name: string
  checked_at: string
  components: HealthComponent[]
}

export interface DashboardMetric {
  label: string
  value: number | string
  trend: string
  tone: string
}

export interface DashboardTaskItem {
  id: string
  title: string
  task_type: string
  status: string
  progress: number
  created_at: string
}

export interface DashboardToolCallItem {
  tool_name: string
  server_name: string | null
  status: string
  duration_ms: number | null
  created_at: string
}

export interface DashboardSummary {
  metrics: DashboardMetric[]
  health: SystemHealth
  recent_tasks: DashboardTaskItem[]
  recent_tool_calls: DashboardToolCallItem[]
  knowledge_distribution: Array<Record<string, unknown>>
  agent_runs: Array<Record<string, unknown>>
  aiops: Record<string, unknown>
}

export interface AuditLogItem {
  id: string
  user_id: string | null
  username: string | null
  action: string
  risk_level: 'low' | 'medium' | 'high' | string
  resource_type: string
  resource_id: string | null
  detail: Record<string, unknown>
  ip_address: string | null
  created_at: string
}

export interface SystemConfigItem {
  key: string
  value: string | number | boolean | string[] | null
  description: string
  secret: boolean
}

export interface DeploymentCheckItem {
  name: string
  status: 'ok' | 'warn' | 'danger' | string
  message: string
  remediation: string | null
  detail: Record<string, unknown>
}

export interface DeploymentCheckReport {
  status: 'ok' | 'warn' | 'danger' | string
  checked_at: string
  items: DeploymentCheckItem[]
}

export interface BackupArtifact {
  name: string
  path: string
  size_bytes: number
  modified_at: string
}

export interface BackupStatusReport {
  status: 'ok' | 'warn' | string
  backup_dir: string
  checked_at: string
  postgres_latest: BackupArtifact | null
  storage_latest: BackupArtifact | null
  warnings: string[]
  commands: Record<string, string>
}

export function getSystemHealth() {
  return request<SystemHealth>('/api/system/health')
}

export function getDashboardSummary() {
  return request<DashboardSummary>('/api/system/dashboard')
}

export function listAuditLogs(params: {
  action?: string
  resource_type?: string
  user_id?: string
  risk_level?: string
  created_from?: string
  created_to?: string
  limit?: number
  offset?: number
} = {}) {
  const searchParams = new URLSearchParams()
  if (params.action) {
    searchParams.set('action', params.action)
  }
  if (params.resource_type) {
    searchParams.set('resource_type', params.resource_type)
  }
  if (params.user_id) {
    searchParams.set('user_id', params.user_id)
  }
  if (params.risk_level) {
    searchParams.set('risk_level', params.risk_level)
  }
  if (params.created_from) {
    searchParams.set('created_from', params.created_from)
  }
  if (params.created_to) {
    searchParams.set('created_to', params.created_to)
  }
  if (params.limit) {
    searchParams.set('limit', String(params.limit))
  }
  if (params.offset) {
    searchParams.set('offset', String(params.offset))
  }
  const queryString = searchParams.toString()
  return request<AuditLogItem[]>(`/api/system/audit-logs${queryString ? `?${queryString}` : ''}`)
}

export function listAuditLogsPage(params: {
  action?: string
  resource_type?: string
  user_id?: string
  risk_level?: string
  created_from?: string
  created_to?: string
  page?: number
  page_size?: number
} = {}) {
  const searchParams = new URLSearchParams()
  searchParams.set('paged', 'true')
  searchParams.set('page', String(params.page ?? 1))
  searchParams.set('page_size', String(params.page_size ?? 20))
  if (params.action) {
    searchParams.set('action', params.action)
  }
  if (params.resource_type) {
    searchParams.set('resource_type', params.resource_type)
  }
  if (params.user_id) {
    searchParams.set('user_id', params.user_id)
  }
  if (params.risk_level) {
    searchParams.set('risk_level', params.risk_level)
  }
  if (params.created_from) {
    searchParams.set('created_from', params.created_from)
  }
  if (params.created_to) {
    searchParams.set('created_to', params.created_to)
  }
  return request<PageResponse<AuditLogItem>>(`/api/system/audit-logs?${searchParams.toString()}`)
}

export async function exportAuditLogs(params: {
  action?: string
  resource_type?: string
  user_id?: string
  risk_level?: string
  created_from?: string
  created_to?: string
  format?: 'csv' | 'json'
  limit?: number
} = {}) {
  const searchParams = new URLSearchParams()
  searchParams.set('format', params.format ?? 'csv')
  if (params.action) searchParams.set('action', params.action)
  if (params.resource_type) searchParams.set('resource_type', params.resource_type)
  if (params.user_id) searchParams.set('user_id', params.user_id)
  if (params.risk_level) searchParams.set('risk_level', params.risk_level)
  if (params.created_from) searchParams.set('created_from', params.created_from)
  if (params.created_to) searchParams.set('created_to', params.created_to)
  if (params.limit) searchParams.set('limit', String(params.limit))
  const headers = new Headers({ Accept: '*/*' })
  const token = getAccessToken()
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }
  const response = await fetch(`/api/system/audit-logs/export?${searchParams.toString()}`, { headers })
  if (!response.ok) {
    throw new Error(`Export failed: ${response.status}`)
  }
  return response.blob()
}

export function getSystemConfig() {
  return request<SystemConfigItem[]>('/api/system/config')
}

export function getDeploymentCheck() {
  return request<DeploymentCheckReport>('/api/system/deployment-check')
}

export function getBackupStatus() {
  return request<BackupStatusReport>('/api/system/backup/status')
}
