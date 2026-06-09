import { EventStreamContentType, fetchEventSource } from '@microsoft/fetch-event-source'

import { getAccessToken, request, type ApiResponse } from './http'

export interface AgentItem {
  id: string
  code: string
  name: string
  description: string | null
  status: string
}

export interface ChatSessionItem {
  id: string
  agent_id: string | null
  title: string
  created_at: string
  updated_at: string
}

export interface ChatSourceItem {
  chunk_id: string
  document_id: string
  file_name: string
  content: string
  score: number
  metadata: Record<string, unknown>
}

export interface ChatMessageItem {
  id: string
  session_id: string
  role: 'user' | 'assistant'
  content: string
  message_metadata: {
    sources?: ChatSourceItem[]
    [key: string]: unknown
  }
  created_at: string
}

export interface ChatSessionDetail extends ChatSessionItem {
  messages: ChatMessageItem[]
}

export interface ChatStreamEvent {
  type: 'agent_start' | 'tool_call' | 'retrieval' | 'content' | 'done' | 'error' | 'heartbeat'
  data: unknown
}

export function listChatAgents() {
  return request<AgentItem[]>('/api/chat/agents')
}

export function listChatSessions() {
  return request<ChatSessionItem[]>('/api/chat/sessions')
}

export function createChatSession(payload: { agent_id?: string | null; title?: string | null }) {
  return request<ChatSessionItem>('/api/chat/sessions', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function getChatSession(sessionId: string) {
  return request<ChatSessionDetail>(`/api/chat/sessions/${sessionId}`)
}

export function deleteChatSession(sessionId: string) {
  return request<{ status: string }>(`/api/chat/sessions/${sessionId}`, {
    method: 'DELETE',
  })
}

export async function streamChatMessage(
  sessionId: string,
  payload: {
    content: string
    knowledge_base_ids: string[]
    top_k: number
  },
  onEvent: (event: ChatStreamEvent) => void,
) {
  const controller = new AbortController()
  let sawDone = false
  let timedOut = false
  let timeoutId: number | undefined
  const resetTimeout = () => {
    if (timeoutId !== undefined) {
      window.clearTimeout(timeoutId)
    }
    timeoutId = window.setTimeout(() => {
      timedOut = true
      controller.abort()
    }, 60000)
  }

  const headers: Record<string, string> = {
    Accept: 'text/event-stream',
    'Content-Type': 'application/json',
  }
  const token = getAccessToken()
  if (token) {
    headers.Authorization = `Bearer ${token}`
  }

  resetTimeout()
  try {
    await fetchEventSource(`/api/chat/sessions/${sessionId}/messages/stream`, {
      method: 'POST',
      headers,
      body: JSON.stringify(payload),
      openWhenHidden: true,
      signal: controller.signal,
      async onopen(response) {
        resetTimeout()
        if (!response.ok) {
          const message = await readStreamError(response)
          throw new Error(message || `Agent stream failed: HTTP ${response.status}`)
        }

        const contentType = response.headers.get('content-type') || ''
        if (!contentType.startsWith(EventStreamContentType)) {
          const message = await readStreamError(response)
          throw new Error(message || `Expected ${EventStreamContentType}, got ${contentType || 'empty content-type'}`)
        }
      },
      onmessage(message) {
        resetTimeout()
        if (!message.data) {
          return
        }

        const event = JSON.parse(message.data) as ChatStreamEvent
        if (event.type === 'heartbeat' || message.event === 'heartbeat') {
          return
        }
        if (event.type === 'done') {
          sawDone = true
        }
        if (event.type === 'error') {
          throw new Error(streamErrorMessage(event.data))
        }

        onEvent(event)
      },
      onclose() {
        if (!sawDone) {
          throw new Error('Agent stream disconnected before completion')
        }
      },
      onerror(error) {
        if (timedOut) {
          throw new Error('Agent stream timed out without new events')
        }
        throw error instanceof Error ? error : new Error(String(error))
      },
    })
  } catch (error) {
    if (timedOut) {
      throw new Error('Agent stream timed out without new events')
    }
    throw error
  } finally {
    if (timeoutId !== undefined) {
      window.clearTimeout(timeoutId)
    }
  }
}

function streamErrorMessage(data: unknown) {
  if (data && typeof data === 'object' && 'message' in data) {
    const payload = data as { message?: unknown; request_id?: unknown }
    const requestId = payload.request_id ? ` (request_id: ${String(payload.request_id)})` : ''
    return `${String(payload.message || 'Agent stream failed')}${requestId}`
  }
  return String(data || 'Agent stream failed')
}

async function readStreamError(response: Response) {
  const text = await response.text()
  if (!text) {
    return ''
  }

  try {
    const body = JSON.parse(text) as ApiResponse<unknown>
    return body.message || text
  } catch {
    return text
  }
}
