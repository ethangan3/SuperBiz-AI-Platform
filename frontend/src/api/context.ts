import { request } from './http'

export interface ContextPreviewPayload {
  session_id: string
  query: string
  system_prompt?: string
  top_k?: number
  memory_types?: string[] | null
}

export interface ContextPreviewResult {
  messages: Array<{ role: string; content: string }>
  budget_report: Record<string, unknown>
  included: Record<string, unknown>
  selected_memories: Array<Record<string, unknown>>
  selected_docs: Array<Record<string, unknown>>
  trimmed_sections: Record<string, unknown>
}

export function previewContext(payload: ContextPreviewPayload) {
  return request<ContextPreviewResult>('/api/context/preview', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}
