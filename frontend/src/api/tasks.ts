import { request, type PageResponse } from './http'

export interface TaskListItem {
  id: string
  source: string
  task_type: string
  status: string
  progress: number
  title: string
  payload: Record<string, unknown>
  result: Record<string, unknown> | null
  error_message: string | null
  worker_job_id: string | null
  created_by: string | null
  created_at: string
  queued_at: string | null
  started_at: string | null
  completed_at: string | null
  cancel_requested_at: string | null
  timeout_seconds: number | null
}

export interface TaskEventItem {
  id: string
  source: string
  task_id: string
  sequence: number
  event_type: string
  level: string
  title: string
  message: string | null
  detail: Record<string, unknown>
  created_at: string
}

export interface TaskLogItem {
  id: string
  source: string
  task_id: string
  level: string
  message: string
  detail: Record<string, unknown>
  created_at: string
}

export interface TaskDetailItem extends TaskListItem {
  events: TaskEventItem[]
  logs: TaskLogItem[]
}

export interface TaskRetryResult {
  id: string
  source: string
  status: string
  message: string
}

export function listTasks(params: { task_type?: string; status?: string; source?: string; limit?: number } = {}) {
  const searchParams = new URLSearchParams()
  if (params.task_type) {
    searchParams.set('task_type', params.task_type)
  }
  if (params.status) {
    searchParams.set('status', params.status)
  }
  if (params.source) {
    searchParams.set('source', params.source)
  }
  if (params.limit) {
    searchParams.set('limit', String(params.limit))
  }

  const queryString = searchParams.toString()
  return request<TaskListItem[]>(`/api/tasks${queryString ? `?${queryString}` : ''}`)
}

export function listTasksPage(
  params: { task_type?: string; status?: string; source?: string; page?: number; page_size?: number } = {},
) {
  const searchParams = new URLSearchParams()
  searchParams.set('paged', 'true')
  searchParams.set('page', String(params.page ?? 1))
  searchParams.set('page_size', String(params.page_size ?? 20))
  if (params.task_type) {
    searchParams.set('task_type', params.task_type)
  }
  if (params.status) {
    searchParams.set('status', params.status)
  }
  if (params.source) {
    searchParams.set('source', params.source)
  }

  return request<PageResponse<TaskListItem>>(`/api/tasks?${searchParams.toString()}`)
}

export function retryTask(source: string, taskId: string) {
  return request<TaskRetryResult>(`/api/tasks/${source}/${taskId}/retry`, {
    method: 'POST',
  })
}

export function getTaskDetail(source: string, taskId: string) {
  return request<TaskDetailItem>(`/api/tasks/${source}/${taskId}`)
}

export function listTaskEvents(source: string, taskId: string) {
  return request<TaskEventItem[]>(`/api/tasks/${source}/${taskId}/events`)
}

export function listTaskLogs(source: string, taskId: string) {
  return request<TaskLogItem[]>(`/api/tasks/${source}/${taskId}/logs`)
}

export function cancelTask(source: string, taskId: string) {
  return request<TaskRetryResult>(`/api/tasks/${source}/${taskId}/cancel`, {
    method: 'POST',
  })
}
