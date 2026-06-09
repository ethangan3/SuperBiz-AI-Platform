import { request } from './http'

export interface AIOpsDiagnosisEventItem {
  id: string
  task_id: string
  sequence: number
  event_type: string
  title: string
  detail: Record<string, unknown>
  created_at: string
}

export interface AIOpsDiagnosisItem {
  id: string
  incident_id: string | null
  cluster: string | null
  namespace: string | null
  service_name: string
  alert_name: string
  time_range: Record<string, unknown>
  problem_description: string | null
  status: string
  progress: number
  report: string | null
  evidence: Array<Record<string, unknown>>
  error_message: string | null
  worker_job_id: string | null
  created_by: string
  created_at: string
  queued_at: string | null
  started_at: string | null
  completed_at: string | null
  cancel_requested_at: string | null
  timeout_seconds?: number | null
}

export interface AIOpsDiagnosisDetail extends AIOpsDiagnosisItem {
  events: AIOpsDiagnosisEventItem[]
}

export interface AIOpsDiagnosisPayload {
  cluster?: string | null
  namespace?: string | null
  service_name: string
  alert_name: string
  time_range: Record<string, unknown>
  problem_description?: string | null
}

export function listDiagnoses(params?: { status?: string; limit?: number }) {
  const search = new URLSearchParams()
  if (params?.status) {
    search.set('status', params.status)
  }
  if (params?.limit) {
    search.set('limit', String(params.limit))
  }
  const suffix = search.toString() ? `?${search.toString()}` : ''
  return request<AIOpsDiagnosisItem[]>(`/api/aiops/diagnoses${suffix}`)
}

export function createDiagnosis(payload: AIOpsDiagnosisPayload) {
  return request<AIOpsDiagnosisDetail>('/api/aiops/diagnoses', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function getDiagnosis(taskId: string) {
  return request<AIOpsDiagnosisDetail>(`/api/aiops/diagnoses/${taskId}`)
}

export function runDiagnosis(taskId: string) {
  return request<AIOpsDiagnosisDetail>(`/api/aiops/diagnoses/${taskId}/run`, {
    method: 'POST',
    body: JSON.stringify({ mode: 'full' }),
  })
}

export function listDiagnosisEvents(taskId: string) {
  return request<AIOpsDiagnosisEventItem[]>(`/api/aiops/diagnoses/${taskId}/events`)
}
