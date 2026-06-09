import { getAccessToken, request, type PageResponse } from './http'

export interface IncidentItem {
  id: string
  title: string
  severity: string
  status: string
  cluster: string | null
  namespace: string | null
  service_name: string
  alert_name: string
  time_range: Record<string, unknown>
  description: string | null
  labels: Record<string, unknown>
  source: string
  current_diagnosis_task_id: string | null
  root_cause: string | null
  impact_summary: string | null
  resolution_summary: string | null
  created_by: string | null
  assignee_id: string | null
  created_at: string
  updated_at: string
  resolved_at: string | null
  closed_at: string | null
  event_count: number
  evidence_count: number
  comment_count: number
}

export interface IncidentEventItem {
  id: string
  incident_id: string
  event_type: string
  title: string
  detail: Record<string, unknown>
  created_by: string | null
  created_at: string
}

export interface IncidentEvidenceItem {
  id: string
  incident_id: string
  diagnosis_task_id: string | null
  source: string
  title: string
  summary: string | null
  severity: string
  confidence: number
  payload: Record<string, unknown>
  created_at: string
}

export interface IncidentCommentItem {
  id: string
  incident_id: string
  body: string
  created_by: string | null
  created_at: string
}

export interface IncidentDetail extends IncidentItem {
  events: IncidentEventItem[]
  evidence: IncidentEvidenceItem[]
  comments: IncidentCommentItem[]
}

export interface IncidentPayload {
  title?: string | null
  severity: string
  cluster?: string | null
  namespace?: string | null
  service_name: string
  alert_name: string
  time_range: Record<string, unknown>
  description?: string | null
  labels?: Record<string, unknown>
  source?: string
  assignee_id?: string | null
}

export interface IncidentUpdatePayload {
  title?: string | null
  severity?: string
  status?: string
  cluster?: string | null
  namespace?: string | null
  service_name?: string
  alert_name?: string
  time_range?: Record<string, unknown>
  description?: string | null
  labels?: Record<string, unknown>
  assignee_id?: string | null
  root_cause?: string | null
  impact_summary?: string | null
  resolution_summary?: string | null
}

export interface IncidentDiagnoseResult {
  incident_id: string
  task_id: string
  status: string
  message: string
}

export function listIncidents(params: { status?: string; severity?: string; service_name?: string; limit?: number } = {}) {
  const search = new URLSearchParams()
  if (params.status) {
    search.set('status', params.status)
  }
  if (params.severity) {
    search.set('severity', params.severity)
  }
  if (params.service_name) {
    search.set('service_name', params.service_name)
  }
  if (params.limit) {
    search.set('limit', String(params.limit))
  }
  const suffix = search.toString() ? `?${search.toString()}` : ''
  return request<IncidentItem[]>(`/api/incidents${suffix}`)
}

export function listIncidentsPage(
  params: {
    status?: string
    severity?: string
    service_name?: string
    alert_name?: string
    page?: number
    page_size?: number
  } = {},
) {
  const search = new URLSearchParams()
  search.set('paged', 'true')
  search.set('page', String(params.page ?? 1))
  search.set('page_size', String(params.page_size ?? 20))
  if (params.status) {
    search.set('status', params.status)
  }
  if (params.severity) {
    search.set('severity', params.severity)
  }
  if (params.service_name) {
    search.set('service_name', params.service_name)
  }
  if (params.alert_name) {
    search.set('alert_name', params.alert_name)
  }
  return request<PageResponse<IncidentItem>>(`/api/incidents?${search.toString()}`)
}

export function createIncident(payload: IncidentPayload) {
  return request<IncidentDetail>('/api/incidents', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function getIncident(incidentId: string) {
  return request<IncidentDetail>(`/api/incidents/${incidentId}`)
}

export function updateIncident(incidentId: string, payload: IncidentUpdatePayload) {
  return request<IncidentDetail>(`/api/incidents/${incidentId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function diagnoseIncident(incidentId: string) {
  return request<IncidentDiagnoseResult>(`/api/incidents/${incidentId}/diagnose`, {
    method: 'POST',
  })
}

export function addIncidentComment(incidentId: string, body: string) {
  return request<IncidentCommentItem>(`/api/incidents/${incidentId}/comments`, {
    method: 'POST',
    body: JSON.stringify({ body }),
  })
}

export function resolveIncident(incidentId: string, payload: { root_cause?: string | null; resolution_summary?: string | null }) {
  return request<IncidentDetail>(`/api/incidents/${incidentId}/resolve`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function closeIncident(incidentId: string) {
  return request<IncidentDetail>(`/api/incidents/${incidentId}/close`, {
    method: 'POST',
  })
}

export async function fetchIncidentReportMarkdown(incidentId: string) {
  const headers = new Headers({ Accept: 'text/markdown' })
  const token = getAccessToken()
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }
  const response = await fetch(`/api/incidents/${incidentId}/report.md`, { headers })
  if (!response.ok) {
    throw new Error(`报告导出失败: ${response.status}`)
  }
  return response.blob()
}
