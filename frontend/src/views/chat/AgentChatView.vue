<script setup lang="ts">
import DOMPurify from 'dompurify'
import hljs from 'highlight.js'
import 'highlight.js/styles/github.css'
import MarkdownIt from 'markdown-it'
import { Delete, Plus, Promotion } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, nextTick, onMounted, ref } from 'vue'

import {
  createChatSession,
  deleteChatSession,
  getChatSession,
  listChatAgents,
  listChatSessions,
  streamChatMessage,
  type AgentItem,
  type ChatMessageItem,
  type ChatSessionItem,
  type ChatSourceItem,
} from '../../api/chat'
import { listKnowledgeBases, type KnowledgeBaseItem } from '../../api/knowledge'
import MainLayout from '../../layouts/MainLayout.vue'

const markdown = new MarkdownIt({
  breaks: true,
  linkify: true,
  highlight(code: string, language: string): string {
    if (language && hljs.getLanguage(language)) {
      return hljs.highlight(code, { language }).value
    }
    return escapeHtml(code)
  },
})

const agents = ref<AgentItem[]>([])
const sessions = ref<ChatSessionItem[]>([])
const messages = ref<ChatMessageItem[]>([])
const knowledgeBases = ref<KnowledgeBaseItem[]>([])
const selectedAgentId = ref('')
const selectedSessionId = ref('')
const selectedKnowledgeBaseIds = ref<string[]>([])
const input = ref('')
const loading = ref(false)
const streaming = ref(false)
const runtimeStatus = ref('就绪')
const messagesRef = ref<HTMLElement | null>(null)

const selectedAgent = computed(() => agents.value.find((item) => item.id === selectedAgentId.value))
const canSend = computed(() => Boolean(input.value.trim()) && !streaming.value)
const suggestionPrompts = [
  '总结这个知识库里 CPU 使用率过高的排查步骤',
  '根据已有文档，给出一次故障处理流程',
  '哪些告警需要优先升级处理？',
]

onMounted(async () => {
  await loadInitialData()
})

async function loadInitialData() {
  loading.value = true
  try {
    const [agentResponse, sessionResponse, knowledgeResponse] = await Promise.all([
      listChatAgents(),
      listChatSessions(),
      listKnowledgeBases(),
    ])
    agents.value = agentResponse.data
    sessions.value = sessionResponse.data
    knowledgeBases.value = knowledgeResponse.data
    selectedAgentId.value = agents.value.find((item) => item.code === 'knowledge_qa')?.id || agents.value[0]?.id || ''
    selectedKnowledgeBaseIds.value = knowledgeBases.value.map((item) => item.id)

    if (sessions.value.length) {
      await openSession(sessions.value[0].id)
    }
  } finally {
    loading.value = false
  }
}

async function refreshSessions() {
  const response = await listChatSessions()
  sessions.value = response.data
}

async function openSession(sessionId: string) {
  selectedSessionId.value = sessionId
  const response = await getChatSession(sessionId)
  messages.value = response.data.messages
  if (response.data.agent_id) {
    selectedAgentId.value = response.data.agent_id
  }
  await scrollToBottom()
}

async function createSession() {
  const response = await createChatSession({
    agent_id: selectedAgentId.value || null,
  })
  await refreshSessions()
  selectedSessionId.value = response.data.id
  messages.value = []
  await scrollToBottom()
}

async function ensureSession() {
  if (!selectedSessionId.value) {
    await createSession()
  }
  return selectedSessionId.value
}

async function removeSession(session: ChatSessionItem) {
  await ElMessageBox.confirm(`确定删除会话“${session.title}”？`, '删除会话', {
    type: 'warning',
    confirmButtonText: '删除',
    cancelButtonText: '取消',
  })
  await deleteChatSession(session.id)
  await refreshSessions()
  if (selectedSessionId.value === session.id) {
    selectedSessionId.value = ''
    messages.value = []
    if (sessions.value.length) {
      await openSession(sessions.value[0].id)
    }
  }
}

async function sendMessage() {
  const content = input.value.trim()
  if (!content || streaming.value) {
    return
  }

  const sessionId = await ensureSession()
  input.value = ''
  streaming.value = true
  runtimeStatus.value = 'Agent 已接收问题'

  const userMessage = buildLocalMessage(sessionId, 'user', content)
  const assistantMessage = buildLocalMessage(sessionId, 'assistant', '')
  messages.value.push(userMessage, assistantMessage)
  await scrollToBottom()

  try {
    await streamChatMessage(
      sessionId,
      {
        content,
        knowledge_base_ids: selectedKnowledgeBaseIds.value,
        top_k: 5,
      },
      (event) => {
        if (event.type === 'agent_start') {
          runtimeStatus.value = 'Agent 正在规划'
        } else if (event.type === 'tool_call') {
          runtimeStatus.value = '知识检索工具运行中'
        } else if (event.type === 'retrieval') {
          const sources = extractSources(event.data)
          assistantMessage.message_metadata.sources = sources
          runtimeStatus.value = `已检索 ${sources.length} 条引用`
        } else if (event.type === 'content') {
          assistantMessage.content += String(event.data ?? '')
          runtimeStatus.value = '模型正在生成回答'
          void scrollToBottom()
        } else if (event.type === 'done') {
          const message = extractDoneMessage(event.data)
          if (message) {
            Object.assign(assistantMessage, message)
          }
          runtimeStatus.value = '完成'
        } else if (event.type === 'error') {
          throw new Error(String(event.data || '对话失败'))
        }
      },
    )
    await refreshSessions()
  } catch (error) {
    assistantMessage.content = error instanceof Error ? error.message : '对话失败'
    ElMessage.error(assistantMessage.content)
  } finally {
    streaming.value = false
    runtimeStatus.value = '就绪'
    await scrollToBottom()
  }
}

function buildLocalMessage(sessionId: string, role: 'user' | 'assistant', content: string): ChatMessageItem {
  return {
    id: `local-${crypto.randomUUID()}`,
    session_id: sessionId,
    role,
    content,
    message_metadata: {},
    created_at: new Date().toISOString(),
  }
}

function extractSources(data: unknown): ChatSourceItem[] {
  if (!data || typeof data !== 'object' || !('sources' in data)) {
    return []
  }
  const sources = (data as { sources: unknown }).sources
  return Array.isArray(sources) ? (sources as ChatSourceItem[]) : []
}

function extractDoneMessage(data: unknown): ChatMessageItem | null {
  if (!data || typeof data !== 'object' || !('message' in data)) {
    return null
  }
  const message = (data as { message: unknown }).message
  return message && typeof message === 'object' ? (message as ChatMessageItem) : null
}

function messageSources(message: ChatMessageItem) {
  return message.message_metadata.sources ?? []
}

function renderMarkdown(content: string) {
  return DOMPurify.sanitize(markdown.render(content || ''))
}

function assistantPlaceholder(message: ChatMessageItem) {
  if (streaming.value && message.role === 'assistant' && !message.content) {
    return runtimeStatus.value === '就绪' ? '思考中...' : runtimeStatus.value
  }

  return '思考中...'
}

function escapeHtml(content: string) {
  return content
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;')
}

function scoreText(score: number) {
  return Number(score).toFixed(4)
}

function formatDate(value: string) {
  return new Date(value).toLocaleString()
}

function useSuggestion(prompt: string) {
  input.value = prompt
}

async function scrollToBottom() {
  await nextTick()
  if (messagesRef.value) {
    messagesRef.value.scrollTop = messagesRef.value.scrollHeight
  }
}
</script>

<template>
  <MainLayout>
    <section v-loading="loading" class="chat-workbench">
      <aside class="chat-sidebar panel">
        <div class="chat-side-header">
          <div>
            <p class="section-kicker">Agent</p>
            <h2>会话</h2>
          </div>
          <ElButton :icon="Plus" type="primary" @click="createSession">新建</ElButton>
        </div>

        <div class="chat-side-controls">
          <ElSelect v-model="selectedAgentId" class="chat-agent-select" placeholder="选择 Agent">
            <ElOption
              v-for="agent in agents"
              :key="agent.id"
              :label="agent.name"
              :value="agent.id"
            />
          </ElSelect>
        </div>

        <div class="chat-session-list">
          <button
            v-for="session in sessions"
            :key="session.id"
            class="chat-session"
            :class="{ active: session.id === selectedSessionId }"
            type="button"
            @click="openSession(session.id)"
          >
            <span>{{ session.title }}</span>
            <small>{{ formatDate(session.updated_at) }}</small>
            <ElButton :icon="Delete" link type="danger" @click.stop="removeSession(session)" />
          </button>
        </div>
      </aside>

      <main class="chat-main panel">
        <div class="chat-toolbar">
          <div>
            <p class="section-kicker">Runtime</p>
            <h2>{{ selectedAgent?.name ?? '知识问答 Agent' }}</h2>
          </div>
          <div class="chat-toolbar-actions">
            <ElTag type="success">{{ runtimeStatus }}</ElTag>
            <ElSelect
              v-model="selectedKnowledgeBaseIds"
              multiple
              collapse-tags
              collapse-tags-tooltip
              placeholder="选择知识库"
              class="chat-kb-select"
            >
              <ElOption
                v-for="knowledgeBase in knowledgeBases"
                :key="knowledgeBase.id"
                :label="knowledgeBase.name"
                :value="knowledgeBase.id"
              />
            </ElSelect>
          </div>
        </div>

        <div ref="messagesRef" class="chat-messages">
          <div v-if="!messages.length" class="chat-empty">
            <p class="section-kicker">Knowledge QA</p>
            <h2>向企业知识库提问</h2>
            <p>选择知识库范围后，Agent 会先检索资料，再基于引用内容生成回答。</p>
            <div class="chat-suggestions">
              <button
                v-for="prompt in suggestionPrompts"
                :key="prompt"
                type="button"
                @click="useSuggestion(prompt)"
              >
                {{ prompt }}
              </button>
            </div>
          </div>

          <article
            v-for="message in messages"
            :key="message.id"
            class="chat-message"
            :class="message.role"
          >
            <div class="message-avatar">{{ message.role === 'assistant' ? 'AI' : '你' }}</div>
            <div class="chat-bubble">
              <div
                v-if="message.role === 'assistant'"
                class="markdown-body"
                v-html="renderMarkdown(message.content || assistantPlaceholder(message))"
              />
              <p v-else>{{ message.content }}</p>
            </div>

            <div v-if="message.role === 'assistant' && messageSources(message).length" class="source-list">
              <ElCollapse>
                <ElCollapseItem title="引用来源" name="sources">
                  <div
                    v-for="source in messageSources(message)"
                    :key="source.chunk_id"
                    class="source-item"
                  >
                    <div class="source-meta">
                      <strong>{{ source.file_name }}</strong>
                      <span>score {{ scoreText(source.score) }}</span>
                    </div>
                    <p>{{ source.content }}</p>
                  </div>
                </ElCollapseItem>
              </ElCollapse>
            </div>
          </article>
        </div>

        <div class="chat-composer">
          <div class="composer-box">
            <ElInput
              v-model="input"
              :autosize="{ minRows: 2, maxRows: 5 }"
              :disabled="streaming"
              type="textarea"
              placeholder="向知识问答 Agent 提问"
              @keydown.ctrl.enter.prevent="sendMessage"
            />
            <ElButton
              :disabled="!canSend"
              :icon="Promotion"
              :loading="streaming"
              type="primary"
              @click="sendMessage"
            >
              发送
            </ElButton>
          </div>
        </div>
      </main>
    </section>
  </MainLayout>
</template>
