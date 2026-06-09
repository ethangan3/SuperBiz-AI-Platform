<script setup lang="ts">
import { ChatLineRound, Refresh, SwitchButton } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import {
  archiveAgent,
  bindAgentKnowledgeBases,
  bindAgentTools,
  createAgentEvalCase,
  createAgentEvalSet,
  getAgent,
  getAgentAnalytics,
  getAgentEvalRun,
  getAgentPromptVersion,
  listAgentEvalCases,
  listAgentEvalSets,
  listAgentPromptVersions,
  listAgentRunsPage,
  listAgents,
  listAvailableTools,
  publishAgent,
  rollbackAgentPromptVersion,
  runAgentEvalSet,
  unpublishAgent,
  updateAgent,
  updateAgentStatus,
  type AgentAnalyticsItem,
  type AgentBindingItem,
  type AgentDetail,
  type AgentEvalCaseItem,
  type AgentEvalRunItem,
  type AgentEvalSetItem,
  type AgentListItem,
  type AgentPromptVersionItem,
  type AgentRunItem,
} from '../../api/agents'
import { listKnowledgeBases, type KnowledgeBaseItem } from '../../api/knowledge'
import MainLayout from '../../layouts/MainLayout.vue'
import { useAuthStore } from '../../stores/auth'

const router = useRouter()
const authStore = useAuthStore()
const agents = ref<AgentListItem[]>([])
const agentDetail = ref<AgentDetail | null>(null)
const knowledgeBases = ref<KnowledgeBaseItem[]>([])
const availableTools = ref<AgentBindingItem[]>([])
const runs = ref<AgentRunItem[]>([])
const promptVersions = ref<AgentPromptVersionItem[]>([])
const selectedPromptVersion = ref<AgentPromptVersionItem | null>(null)
const promptDrawerVisible = ref(false)
const analytics = ref<AgentAnalyticsItem | null>(null)
const evalSets = ref<AgentEvalSetItem[]>([])
const evalCases = ref<AgentEvalCaseItem[]>([])
const selectedEvalSetId = ref('')
const lastEvalRun = ref<AgentEvalRunItem | null>(null)
const selectedAgentId = ref('')
const selectedKnowledgeBaseIds = ref<string[]>([])
const selectedToolIds = ref<string[]>([])
const loading = ref(false)
const detailLoading = ref(false)
const saving = ref(false)
const evalLoading = ref(false)
const activeTab = ref('config')
const evalTopK = ref(5)
const runPagination = reactive({
  page: 1,
  page_size: 20,
  total: 0,
})
const activeRunStatuses = new Set(['pending', 'queued', 'running'])
let evalRefreshTimer: number | undefined

const form = reactive({
  name: '',
  description: '',
  system_prompt: '',
  model: '',
  temperature: 0.2,
  max_tokens: 4096,
  change_note: '',
})

const evalSetForm = reactive({
  name: '',
  description: '',
})

const evalCaseForm = reactive({
  input: '',
  expected_output: '',
  expected_sources: '',
  should_call_tools: true,
  tags: '',
})

const canManageAgent = computed(() => authStore.hasPermission('agents:manage'))
const canPublishAgent = computed(() => authStore.hasPermission('agents:publish'))
const canEvaluateAgent = computed(() => authStore.hasPermission('agents:evaluate'))
const canViewAnalytics = computed(() => authStore.hasPermission('agents:analytics'))

const modelDistributionRows = computed(() =>
  Object.entries(analytics.value?.model_distribution ?? {}).map(([model, count]) => ({ model, count })),
)

async function loadAgents() {
  loading.value = true
  try {
    const [agentResponse, knowledgeResponse, toolResponse] = await Promise.all([
      listAgents(),
      listKnowledgeBases(),
      listAvailableTools(),
    ])
    agents.value = agentResponse.data
    knowledgeBases.value = knowledgeResponse.data
    availableTools.value = toolResponse.data

    if (!selectedAgentId.value && agents.value.length) {
      selectedAgentId.value = agents.value[0].id
    }
    if (selectedAgentId.value) {
      await openAgent(selectedAgentId.value)
    }
  } finally {
    loading.value = false
  }
}

async function openAgent(agentId: string) {
  selectedAgentId.value = agentId
  runPagination.page = 1
  detailLoading.value = true
  try {
    const response = await getAgent(agentId)
    applyAgentDetail(response.data)
    await Promise.allSettled([
      refreshRuns(),
      canManageAgent.value ? refreshPromptVersions() : Promise.resolve(),
      canViewAnalytics.value ? refreshAnalytics() : Promise.resolve(),
      canEvaluateAgent.value ? refreshEvalSets() : Promise.resolve(),
    ])
  } finally {
    detailLoading.value = false
  }
}

function applyAgentDetail(agent: AgentDetail) {
  agentDetail.value = agent
  syncForm(agent)
  runs.value = agent.recent_runs
}

function syncForm(agent: AgentDetail) {
  form.name = agent.name
  form.description = agent.description ?? ''
  form.system_prompt = agent.system_prompt
  form.model = String(agent.model_config.model ?? '')
  form.temperature = Number(agent.model_config.temperature ?? 0.2)
  form.max_tokens = Number(agent.model_config.max_tokens ?? 4096)
  form.change_note = ''
  selectedKnowledgeBaseIds.value = agent.knowledge_bases.map((item) => item.id)
  selectedToolIds.value = agent.tools.map((item) => item.id)
}

async function saveAgentConfig() {
  if (!agentDetail.value) {
    return
  }
  saving.value = true
  try {
    const modelConfig: Record<string, unknown> = {
      ...agentDetail.value.model_config,
      temperature: Number(form.temperature),
      max_tokens: Number(form.max_tokens),
      stream: true,
    }
    if (form.model.trim()) {
      modelConfig.model = form.model.trim()
    } else {
      delete modelConfig.model
    }

    const response = await updateAgent(agentDetail.value.id, {
      name: form.name,
      description: form.description || null,
      system_prompt: form.system_prompt,
      model_config: modelConfig,
      change_note: form.change_note || null,
    })
    applyAgentDetail(response.data)
    await Promise.allSettled([refreshAgentListOnly(), refreshPromptVersions()])
    ElMessage.success('Agent 配置已保存')
  } finally {
    saving.value = false
  }
}

async function saveBindings() {
  if (!agentDetail.value) {
    return
  }
  saving.value = true
  try {
    await bindAgentKnowledgeBases(agentDetail.value.id, selectedKnowledgeBaseIds.value)
    const response = await bindAgentTools(agentDetail.value.id, selectedToolIds.value)
    applyAgentDetail(response.data)
    await refreshAgentListOnly()
    ElMessage.success('Agent 绑定已保存')
  } finally {
    saving.value = false
  }
}

async function toggleStatus() {
  if (!agentDetail.value) {
    return
  }
  const nextStatus = agentDetail.value.status === 'enabled' ? 'disabled' : 'enabled'
  const response = await updateAgentStatus(agentDetail.value.id, nextStatus)
  applyAgentDetail(response.data)
  await refreshAgentListOnly()
  ElMessage.success(nextStatus === 'enabled' ? 'Agent 已启用' : 'Agent 已停用')
}

async function publishCurrentAgent() {
  if (!agentDetail.value) {
    return
  }
  const response = await publishAgent(agentDetail.value.id)
  applyAgentDetail(response.data)
  await refreshAgentListOnly()
  ElMessage.success('Agent 已发布')
}

async function unpublishCurrentAgent() {
  if (!agentDetail.value) {
    return
  }
  const response = await unpublishAgent(agentDetail.value.id)
  applyAgentDetail(response.data)
  await refreshAgentListOnly()
  ElMessage.success('Agent 已转入测试态')
}

async function archiveCurrentAgent() {
  if (!agentDetail.value) {
    return
  }
  await ElMessageBox.confirm('归档后 Agent 会被停用，确定继续吗？', '归档 Agent', {
    confirmButtonText: '归档',
    cancelButtonText: '取消',
    type: 'warning',
  })
  const response = await archiveAgent(agentDetail.value.id)
  applyAgentDetail(response.data)
  await refreshAgentListOnly()
  ElMessage.success('Agent 已归档')
}

async function refreshRuns() {
  if (!agentDetail.value) {
    return
  }
  const response = await listAgentRunsPage(agentDetail.value.id, {
    page: runPagination.page,
    page_size: runPagination.page_size,
  })
  runs.value = response.data.items
  runPagination.page = response.data.meta.page
  runPagination.page_size = response.data.meta.page_size
  runPagination.total = response.data.meta.total
}

function handleRunPageChange(page: number) {
  runPagination.page = page
  void refreshRuns()
}

function handleRunPageSizeChange(pageSize: number) {
  runPagination.page = 1
  runPagination.page_size = pageSize
  void refreshRuns()
}

async function refreshPromptVersions() {
  if (!agentDetail.value || !canManageAgent.value) {
    promptVersions.value = []
    return
  }
  const response = await listAgentPromptVersions(agentDetail.value.id)
  promptVersions.value = response.data
}

async function openPromptVersion(version: AgentPromptVersionItem) {
  if (!agentDetail.value) {
    return
  }
  const response = await getAgentPromptVersion(agentDetail.value.id, version.id)
  selectedPromptVersion.value = response.data
  promptDrawerVisible.value = true
}

async function rollbackPromptVersion(version: AgentPromptVersionItem) {
  if (!agentDetail.value) {
    return
  }
  await ElMessageBox.confirm(`确定回滚到 v${version.version} 吗？`, '回滚 Prompt 版本', {
    confirmButtonText: '回滚',
    cancelButtonText: '取消',
    type: 'warning',
  })
  const response = await rollbackAgentPromptVersion(agentDetail.value.id, version.id)
  applyAgentDetail(response.data)
  await refreshPromptVersions()
  ElMessage.success(`已回滚到 v${version.version}`)
}

async function refreshAnalytics() {
  if (!agentDetail.value || !canViewAnalytics.value) {
    analytics.value = null
    return
  }
  const response = await getAgentAnalytics(agentDetail.value.id)
  analytics.value = response.data
}

async function refreshEvalSets() {
  if (!agentDetail.value || !canEvaluateAgent.value) {
    evalSets.value = []
    evalCases.value = []
    selectedEvalSetId.value = ''
    return
  }
  const response = await listAgentEvalSets(agentDetail.value.id)
  evalSets.value = response.data
  if (!selectedEvalSetId.value || !evalSets.value.some((item) => item.id === selectedEvalSetId.value)) {
    selectedEvalSetId.value = evalSets.value[0]?.id ?? ''
  }
  if (selectedEvalSetId.value) {
    await refreshEvalCases()
  } else {
    evalCases.value = []
  }
}

async function refreshEvalCases() {
  if (!agentDetail.value || !selectedEvalSetId.value) {
    evalCases.value = []
    return
  }
  const response = await listAgentEvalCases(agentDetail.value.id, selectedEvalSetId.value)
  evalCases.value = response.data
}

async function createEvalSet() {
  if (!agentDetail.value || !evalSetForm.name.trim()) {
    return
  }
  const response = await createAgentEvalSet(agentDetail.value.id, {
    name: evalSetForm.name.trim(),
    description: evalSetForm.description.trim() || null,
  })
  evalSetForm.name = ''
  evalSetForm.description = ''
  selectedEvalSetId.value = response.data.id
  await refreshEvalSets()
  ElMessage.success('评测集已创建')
}

async function createEvalCase() {
  if (!agentDetail.value || !selectedEvalSetId.value || !evalCaseForm.input.trim()) {
    return
  }
  const response = await createAgentEvalCase(agentDetail.value.id, selectedEvalSetId.value, {
    input: evalCaseForm.input.trim(),
    expected_output: evalCaseForm.expected_output.trim() || null,
    expected_sources: splitList(evalCaseForm.expected_sources),
    should_call_tools: evalCaseForm.should_call_tools,
    tags: splitList(evalCaseForm.tags),
  })
  evalCases.value.push(response.data)
  evalCaseForm.input = ''
  evalCaseForm.expected_output = ''
  evalCaseForm.expected_sources = ''
  evalCaseForm.tags = ''
  await refreshEvalSets()
  ElMessage.success('评测用例已添加')
}

async function runEvalSet() {
  if (!agentDetail.value || !selectedEvalSetId.value) {
    return
  }
  evalLoading.value = true
  try {
    const response = await runAgentEvalSet(agentDetail.value.id, selectedEvalSetId.value, evalTopK.value)
    lastEvalRun.value = response.data
    ElMessage.success('Agent 评测任务已入队')
  } finally {
    evalLoading.value = false
  }
}

async function refreshEvalRun() {
  if (!agentDetail.value || !lastEvalRun.value) {
    return
  }
  const response = await getAgentEvalRun(agentDetail.value.id, lastEvalRun.value.id)
  lastEvalRun.value = response.data
}

async function autoRefreshEvalRun() {
  if (lastEvalRun.value && activeRunStatuses.has(lastEvalRun.value.status)) {
    try {
      await refreshEvalRun()
    } catch {
      // Keep background polling quiet; manual refresh still reports errors through the request layer.
    }
  }
}

async function refreshAgentListOnly() {
  const response = await listAgents()
  agents.value = response.data
}

function openChatDebug() {
  router.push({ name: 'chat' })
}

function splitList(value: string) {
  return value
    .replaceAll('，', ',')
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)
}

function statusType(status: string) {
  if (status === 'enabled' || status === 'success' || status === 'published') {
    return 'success'
  }
  if (status === 'failed' || status === 'disabled') {
    return 'danger'
  }
  if (status === 'running' || status === 'queued' || status === 'testing') {
    return 'warning'
  }
  return 'info'
}

function formatDate(value: string | null) {
  return value ? new Date(value).toLocaleString() : '-'
}

function formatPercent(value: number | unknown) {
  const numberValue = typeof value === 'number' ? value : Number(value ?? 0)
  return `${Math.round(numberValue * 100)}%`
}

function formatNumber(value: number | null | undefined) {
  return typeof value === 'number' ? value.toLocaleString() : '-'
}

function formatCost(value: number | null | undefined) {
  return typeof value === 'number' ? `$${value.toFixed(6)}` : '-'
}

onMounted(async () => {
  await loadAgents()
  evalRefreshTimer = window.setInterval(autoRefreshEvalRun, 5000)
})

onUnmounted(() => {
  if (evalRefreshTimer) {
    window.clearInterval(evalRefreshTimer)
  }
})
</script>

<template>
  <MainLayout>
    <section v-loading="loading" class="agent-center-grid">
      <aside class="management-panel agent-list-panel">
        <div class="management-header">
          <div>
            <span class="section-kicker">Agents</span>
            <h2>Agent 应用</h2>
          </div>
          <ElButton :icon="Refresh" @click="loadAgents" />
        </div>

        <div class="agent-list">
          <button
            v-for="agent in agents"
            :key="agent.id"
            class="agent-list-item"
            :class="{ active: agent.id === selectedAgentId }"
            type="button"
            @click="openAgent(agent.id)"
          >
            <span>{{ agent.name }}</span>
            <ElTag :type="statusType(agent.status)" size="small">{{ agent.status }}</ElTag>
            <small>{{ agent.code }} · {{ agent.lifecycle_status }}</small>
          </button>
        </div>
      </aside>

      <section v-if="agentDetail" v-loading="detailLoading" class="management-panel agent-detail-panel">
        <div class="management-header">
          <div>
            <span class="section-kicker">{{ agentDetail.code }}</span>
            <h2>{{ agentDetail.name }}</h2>
          </div>
          <div class="header-actions">
            <ElTag :type="statusType(agentDetail.status)">{{ agentDetail.status }}</ElTag>
            <ElTag :type="statusType(agentDetail.lifecycle_status)">{{ agentDetail.lifecycle_status }}</ElTag>
            <ElButton :icon="ChatLineRound" @click="openChatDebug">调试</ElButton>
            <ElButton v-if="canPublishAgent" type="success" @click="publishCurrentAgent">发布</ElButton>
            <ElButton v-if="canPublishAgent" @click="unpublishCurrentAgent">转测试</ElButton>
            <ElButton v-if="canPublishAgent" type="danger" plain @click="archiveCurrentAgent">归档</ElButton>
            <ElButton
              v-if="canManageAgent"
              :icon="SwitchButton"
              :type="agentDetail.status === 'enabled' ? 'warning' : 'success'"
              @click="toggleStatus"
            >
              {{ agentDetail.status === 'enabled' ? '停用' : '启用' }}
            </ElButton>
          </div>
        </div>

        <div class="agent-summary-row">
          <div>
            <span>知识库</span>
            <strong>{{ agentDetail.knowledge_base_count }}</strong>
          </div>
          <div>
            <span>工具</span>
            <strong>{{ agentDetail.tool_count }}</strong>
          </div>
          <div>
            <span>运行次数</span>
            <strong>{{ agentDetail.run_count }}</strong>
          </div>
          <div>
            <span>最近运行</span>
            <strong>{{ formatDate(agentDetail.last_run_at) }}</strong>
          </div>
        </div>

        <ElTabs v-model="activeTab" class="agent-tabs">
          <ElTabPane label="基础配置" name="config">
            <ElForm label-position="top">
              <ElFormItem label="名称">
                <ElInput v-model.trim="form.name" :disabled="!canManageAgent" />
              </ElFormItem>
              <ElFormItem label="描述">
                <ElInput v-model.trim="form.description" :disabled="!canManageAgent" :rows="2" type="textarea" />
              </ElFormItem>
              <ElFormItem label="系统 Prompt">
                <ElInput v-model="form.system_prompt" :disabled="!canManageAgent" :rows="7" type="textarea" />
              </ElFormItem>
              <div class="agent-config-grid">
                <ElFormItem label="模型">
                  <ElInput v-model.trim="form.model" :disabled="!canManageAgent" placeholder="为空时使用全局模型" />
                </ElFormItem>
                <ElFormItem label="Temperature">
                  <ElInputNumber
                    v-model="form.temperature"
                    :disabled="!canManageAgent"
                    :max="2"
                    :min="0"
                    :precision="2"
                    :step="0.1"
                    controls-position="right"
                  />
                </ElFormItem>
                <ElFormItem label="Max Tokens">
                  <ElInputNumber
                    v-model="form.max_tokens"
                    :disabled="!canManageAgent"
                    :max="32768"
                    :min="256"
                    :step="256"
                    controls-position="right"
                  />
                </ElFormItem>
              </div>
              <ElFormItem v-if="canManageAgent" label="变更说明">
                <ElInput v-model.trim="form.change_note" :rows="2" type="textarea" placeholder="这次 Prompt 或模型配置为什么调整" />
              </ElFormItem>
              <ElButton v-if="canManageAgent" :loading="saving" type="primary" @click="saveAgentConfig">
                保存配置
              </ElButton>
            </ElForm>
          </ElTabPane>

          <ElTabPane label="Prompt 版本" name="versions">
            <div class="agent-runs-header">
              <ElButton :icon="Refresh" @click="refreshPromptVersions">刷新</ElButton>
            </div>
            <ElTable :data="promptVersions" border>
              <ElTableColumn label="版本" width="90">
                <template #default="{ row }">v{{ row.version }}</template>
              </ElTableColumn>
              <ElTableColumn label="说明" prop="change_note" min-width="220" show-overflow-tooltip />
              <ElTableColumn label="创建人" prop="created_by" min-width="160" show-overflow-tooltip />
              <ElTableColumn label="创建时间" min-width="180">
                <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
              </ElTableColumn>
              <ElTableColumn v-if="canManageAgent" label="操作" width="180">
                <template #default="{ row }">
                  <div class="table-action-row">
                    <ElButton size="small" @click="openPromptVersion(row)">查看</ElButton>
                    <ElButton size="small" type="warning" @click="rollbackPromptVersion(row)">回滚</ElButton>
                  </div>
                </template>
              </ElTableColumn>
            </ElTable>
          </ElTabPane>

          <ElTabPane label="绑定" name="bindings">
            <ElForm label-position="top">
              <ElFormItem label="知识库">
                <ElSelect
                  v-model="selectedKnowledgeBaseIds"
                  :disabled="!canManageAgent"
                  collapse-tags
                  collapse-tags-tooltip
                  multiple
                  placeholder="选择知识库"
                >
                  <ElOption
                    v-for="knowledgeBase in knowledgeBases"
                    :key="knowledgeBase.id"
                    :label="knowledgeBase.name"
                    :value="knowledgeBase.id"
                  />
                </ElSelect>
              </ElFormItem>
              <ElFormItem label="工具">
                <ElSelect
                  v-model="selectedToolIds"
                  :disabled="!canManageAgent"
                  collapse-tags
                  collapse-tags-tooltip
                  multiple
                  placeholder="选择工具"
                >
                  <ElOption v-for="tool in availableTools" :key="tool.id" :label="tool.name" :value="tool.id" />
                </ElSelect>
              </ElFormItem>
              <ElButton v-if="canManageAgent" :loading="saving" type="primary" @click="saveBindings">
                保存绑定
              </ElButton>
            </ElForm>
          </ElTabPane>

          <ElTabPane label="评测" name="evaluation">
            <ElEmpty v-if="!canEvaluateAgent" description="当前账号没有 Agent 评测权限" />
            <div v-else class="agent-eval-layout">
              <section class="agent-eval-section">
                <div class="agent-subheader">
                  <h3>评测集</h3>
                  <ElButton :icon="Refresh" @click="refreshEvalSets">刷新</ElButton>
                </div>
                <div class="agent-inline-form">
                  <ElInput v-model.trim="evalSetForm.name" placeholder="评测集名称" />
                  <ElInput v-model.trim="evalSetForm.description" placeholder="描述" />
                  <ElButton type="primary" @click="createEvalSet">新建</ElButton>
                </div>
                <ElSelect v-model="selectedEvalSetId" class="agent-wide-control" placeholder="选择评测集" @change="refreshEvalCases">
                  <ElOption
                    v-for="evalSet in evalSets"
                    :key="evalSet.id"
                    :label="`${evalSet.name} (${evalSet.case_count})`"
                    :value="evalSet.id"
                  />
                </ElSelect>
              </section>

              <section class="agent-eval-section">
                <h3>评测用例</h3>
                <ElForm label-position="top">
                  <ElFormItem label="输入">
                    <ElInput v-model="evalCaseForm.input" :rows="2" type="textarea" />
                  </ElFormItem>
                  <ElFormItem label="期望关键词">
                    <ElInput v-model="evalCaseForm.expected_output" placeholder="用逗号分隔关键词" />
                  </ElFormItem>
                  <div class="agent-config-grid">
                    <ElFormItem label="期望来源">
                      <ElInput v-model="evalCaseForm.expected_sources" placeholder="文件名或 source_key，逗号分隔" />
                    </ElFormItem>
                    <ElFormItem label="标签">
                      <ElInput v-model="evalCaseForm.tags" placeholder="逗号分隔" />
                    </ElFormItem>
                    <ElFormItem label="应调用工具">
                      <ElSwitch v-model="evalCaseForm.should_call_tools" />
                    </ElFormItem>
                  </div>
                  <ElButton type="primary" @click="createEvalCase">添加用例</ElButton>
                </ElForm>

                <ElTable :data="evalCases" border>
                  <ElTableColumn label="输入" prop="input" min-width="220" show-overflow-tooltip />
                  <ElTableColumn label="期望关键词" prop="expected_output" min-width="180" show-overflow-tooltip />
                  <ElTableColumn label="工具" width="90">
                    <template #default="{ row }">{{ row.should_call_tools ? '是' : '否' }}</template>
                  </ElTableColumn>
                </ElTable>
              </section>

              <section class="agent-eval-section">
                <div class="agent-subheader">
                  <h3>运行评测</h3>
                  <div class="table-action-row">
                    <ElInputNumber v-model="evalTopK" :min="1" :max="20" controls-position="right" />
                    <ElButton :loading="evalLoading" type="primary" @click="runEvalSet">运行</ElButton>
                    <ElButton v-if="lastEvalRun" @click="refreshEvalRun">刷新结果</ElButton>
                  </div>
                </div>
                <div v-if="lastEvalRun" class="agent-eval-result">
                  <div>
                    <span>状态</span>
                    <ElTag :type="statusType(lastEvalRun.status)">{{ lastEvalRun.status }}</ElTag>
                  </div>
                  <div>
                    <span>平均分</span>
                    <strong>{{ Number(lastEvalRun.score || 0).toFixed(2) }}</strong>
                  </div>
                  <div>
                    <span>通过率</span>
                    <strong>{{ formatPercent(lastEvalRun.summary.pass_rate) }}</strong>
                  </div>
                  <div>
                    <span>任务</span>
                    <strong>{{ lastEvalRun.task_id ?? '-' }}</strong>
                  </div>
                </div>
                <ElTable v-if="lastEvalRun?.results.length" :data="lastEvalRun.results" border>
                  <ElTableColumn label="结果" width="90">
                    <template #default="{ row }">
                      <ElTag :type="row.passed ? 'success' : 'danger'">{{ row.passed ? '通过' : '未过' }}</ElTag>
                    </template>
                  </ElTableColumn>
                  <ElTableColumn label="分数" width="90">
                    <template #default="{ row }">{{ Number(row.score).toFixed(2) }}</template>
                  </ElTableColumn>
                  <ElTableColumn label="原因" prop="reason" min-width="260" show-overflow-tooltip />
                  <ElTableColumn label="实际输出" prop="actual_output" min-width="260" show-overflow-tooltip />
                </ElTable>
              </section>
            </div>
          </ElTabPane>

          <ElTabPane label="运行分析" name="analytics">
            <ElEmpty v-if="!canViewAnalytics" description="当前账号没有运行分析权限" />
            <div v-else>
              <div class="agent-runs-header">
                <ElButton :icon="Refresh" @click="refreshAnalytics">刷新</ElButton>
              </div>
              <div class="agent-analytics-grid">
                <div>
                  <span>总运行</span>
                  <strong>{{ analytics?.total_runs ?? 0 }}</strong>
                </div>
                <div>
                  <span>成功率</span>
                  <strong>{{ formatPercent(analytics?.success_rate ?? 0) }}</strong>
                </div>
                <div>
                  <span>平均耗时</span>
                  <strong>{{ formatNumber(analytics?.avg_duration_ms) }} ms</strong>
                </div>
                <div>
                  <span>P95 耗时</span>
                  <strong>{{ formatNumber(analytics?.p95_duration_ms) }} ms</strong>
                </div>
                <div>
                  <span>Total Tokens</span>
                  <strong>{{ formatNumber(analytics?.total_tokens) }}</strong>
                </div>
                <div>
                  <span>估算成本</span>
                  <strong>{{ formatCost(analytics?.estimated_cost) }}</strong>
                </div>
                <div>
                  <span>工具调用</span>
                  <strong>{{ formatNumber(analytics?.tool_call_count) }}</strong>
                </div>
                <div>
                  <span>失败次数</span>
                  <strong>{{ analytics?.failed_runs ?? 0 }}</strong>
                </div>
              </div>
              <ElTable :data="modelDistributionRows" border>
                <ElTableColumn label="模型" prop="model" min-width="220" />
                <ElTableColumn label="调用次数" prop="count" width="120" />
              </ElTable>
            </div>
          </ElTabPane>

          <ElTabPane label="运行记录" name="runs">
            <div class="agent-runs-header">
              <ElButton :icon="Refresh" @click="refreshRuns">刷新</ElButton>
            </div>
            <ElTable :data="runs" border>
              <ElTableColumn label="状态" width="110">
                <template #default="{ row }">
                  <ElTag :type="statusType(row.status)">{{ row.status }}</ElTag>
                </template>
              </ElTableColumn>
              <ElTableColumn label="输入" prop="input_summary" min-width="220" show-overflow-tooltip />
              <ElTableColumn label="输出" prop="output_summary" min-width="240" show-overflow-tooltip />
              <ElTableColumn label="模型" prop="model" width="160" show-overflow-tooltip />
              <ElTableColumn label="版本" width="90">
                <template #default="{ row }">{{ row.prompt_version_id ? '已记录' : '-' }}</template>
              </ElTableColumn>
              <ElTableColumn label="Tokens" prop="total_tokens" width="110" />
              <ElTableColumn label="工具" prop="tool_call_count" width="90" />
              <ElTableColumn label="耗时" width="110">
                <template #default="{ row }">{{ row.duration_ms ?? '-' }} ms</template>
              </ElTableColumn>
              <ElTableColumn label="时间" min-width="180">
                <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
              </ElTableColumn>
            </ElTable>
            <ElPagination
              v-model:current-page="runPagination.page"
              v-model:page-size="runPagination.page_size"
              class="table-pagination"
              layout="total, sizes, prev, pager, next"
              :page-sizes="[10, 20, 50, 100]"
              :total="runPagination.total"
              @current-change="handleRunPageChange"
              @size-change="handleRunPageSizeChange"
            />
          </ElTabPane>
        </ElTabs>
      </section>
    </section>

    <ElDrawer v-model="promptDrawerVisible" title="Prompt 版本详情" size="52%">
      <div v-if="selectedPromptVersion" class="agent-prompt-drawer">
        <div class="agent-eval-result">
          <div>
            <span>版本</span>
            <strong>v{{ selectedPromptVersion.version }}</strong>
          </div>
          <div>
            <span>创建时间</span>
            <strong>{{ formatDate(selectedPromptVersion.created_at) }}</strong>
          </div>
        </div>
        <h3>系统 Prompt</h3>
        <pre class="json-preview">{{ selectedPromptVersion.system_prompt }}</pre>
        <h3>模型配置</h3>
        <pre class="json-preview">{{ JSON.stringify(selectedPromptVersion.model_config, null, 2) }}</pre>
      </div>
    </ElDrawer>
  </MainLayout>
</template>
