import { request } from './http'

export interface MemoryItem {
  memory_id: string
  user_id: string
  session_id: string | null
  scope: string
  memory_type: string
  content: string
  summary: string | null
  metadata: Record<string, unknown>
  source: string
  confidence: number
  importance: number
  access_count: number
  status: string
  reason: string | null
  needs_confirmation: boolean
  source_message_id: string | null
  last_accessed_at: string | null
  created_at: string
  updated_at: string
  expires_at: string | null
}

export interface MemoryUpdatePayload {
  status?: string
  reason?: string | null
  needs_confirmation?: boolean
  metadata?: Record<string, unknown>
}

export function listMemories(params: { memory_type?: string; status?: string } = {}) {
  const search = new URLSearchParams()
  if (params.memory_type) {
    search.set('memory_type', params.memory_type)
  }
  if (params.status) {
    search.set('status', params.status)
  }
  const suffix = search.toString() ? `?${search.toString()}` : ''
  return request<MemoryItem[]>(`/api/memory${suffix}`)
}

export function updateMemory(memoryId: string, payload: MemoryUpdatePayload) {
  return request<MemoryItem>(`/api/memory/${memoryId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function deleteMemory(memoryId: string) {
  return request<{ status: string }>(`/api/memory/${memoryId}`, { method: 'DELETE' })
}
