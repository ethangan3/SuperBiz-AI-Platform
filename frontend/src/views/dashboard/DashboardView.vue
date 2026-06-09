<script setup lang="ts">
import { BarChart, PieChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { computed, onMounted, ref } from 'vue'
import VChart from 'vue-echarts'
import { useRouter } from 'vue-router'

import { getDashboardSummary, type DashboardSummary } from '../../api/system'
import MainLayout from '../../layouts/MainLayout.vue'
import { useSystemStore } from '../../stores/system'

use([CanvasRenderer, PieChart, BarChart, GridComponent, LegendComponent, TooltipComponent])

const router = useRouter()
const systemStore = useSystemStore()
const summary = ref<DashboardSummary | null>(null)
const loading = ref(false)

const metrics = computed(() => summary.value?.metrics ?? [])
const healthItems = computed(() => summary.value?.health.components ?? [])
const agents = computed(() => summary.value?.agent_runs ?? [])
const tasks = computed(() => summary.value?.recent_tasks ?? [])
const toolCalls = computed(() => summary.value?.recent_tool_calls ?? [])
const aiops = computed(() => summary.value?.aiops ?? {})
const latestAiops = computed(() => (aiops.value.latest ?? null) as Record<string, unknown> | null)

const knowledgeChartOption = computed(() => ({
  tooltip: { trigger: 'item' },
  legend: { bottom: 0, left: 'center' },
  series: [
    {
      name: '文档数',
      type: 'pie',
      radius: ['42%', '68%'],
      center: ['50%', '43%'],
      data: summary.value?.knowledge_distribution ?? [],
    },
  ],
}))

const agentChartOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  grid: { left: 28, right: 12, top: 22, bottom: 28 },
  xAxis: {
    type: 'category',
    data: agents.value.map((item) => String(item.code)),
    axisLabel: { interval: 0 },
  },
  yAxis: { type: 'value' },
  series: [
    {
      name: '运行次数',
      type: 'bar',
      data: agents.value.map((item) => Number(item.run_count ?? 0)),
      itemStyle: { color: '#20a67a' },
    },
  ],
}))

async function loadDashboard() {
  loading.value = true
  try {
    const dashboardResponse = await getDashboardSummary()
    summary.value = dashboardResponse.data
    systemStore.health = dashboardResponse.data.health
    systemStore.requestId = dashboardResponse.request_id ?? ''
    systemStore.error = ''
    systemStore.loading = false
  } finally {
    loading.value = false
  }
}

function statusType(status: string) {
  if (status === 'ok' || status === 'success' || status === 'online' || status === 'enabled') {
    return 'ok'
  }
  if (status === 'danger' || status === 'failed' || status === 'offline') {
    return 'danger'
  }
  return 'warn'
}

function statusTagType(status: string) {
  if (status === 'ok' || status === 'success') {
    return 'success'
  }
  if (status === 'danger' || status === 'failed') {
    return 'danger'
  }
  return 'warning'
}

function formatDate(value: string | null | undefined) {
  return value ? new Date(value).toLocaleString() : '-'
}

onMounted(loadDashboard)
</script>

<template>
  <MainLayout>
    <section v-loading="loading" class="dashboard-stack">
      <section class="hero-panel">
        <div class="hero-copy">
          <span class="section-kicker">Unified AI Agent Console</span>
          <h2>把知识库、Agent、MCP 工具和 AIOps 诊断收束到一个可治理平台。</h2>
          <p>
            当前环境 {{ summary?.health.environment ?? systemStore.health?.environment ?? '--' }}，
            系统状态 {{ systemStore.statusText }}。
          </p>
        </div>
        <div class="hero-metrics">
          <div>
            <span>后端状态</span>
            <strong>{{ systemStore.statusText }}</strong>
          </div>
          <div>
            <span>AIOps 成功率</span>
            <strong>{{ aiops.success_rate ?? 0 }}%</strong>
          </div>
        </div>
      </section>

      <section class="metric-grid" aria-label="平台概览指标">
        <article v-for="item in metrics" :key="item.label" class="metric-card" :class="`tone-${item.tone}`">
          <span>{{ item.label }}</span>
          <strong>{{ item.value }}</strong>
          <small>{{ item.trend }}</small>
        </article>
      </section>

      <section class="content-grid">
        <article class="panel panel-large">
          <div class="panel-header">
            <div>
              <span class="section-kicker">AIOps</span>
              <h2>最新诊断</h2>
            </div>
            <ElTag :type="statusTagType(String(latestAiops?.status ?? 'pending'))">
              {{ latestAiops?.status ?? '暂无' }}
            </ElTag>
          </div>
          <div class="diagnosis-layout">
            <div class="radar-card">
              <div class="radar-ring">
                <span>{{ aiops.success_rate ?? 0 }}%</span>
              </div>
              <p>诊断成功率</p>
            </div>
            <div class="evidence-list">
              <div class="evidence-row">
                <span>服务</span>
                <strong>{{ latestAiops?.service_name ?? '-' }}</strong>
                <small>{{ latestAiops?.alert_name ?? '暂无诊断' }}</small>
              </div>
              <div class="evidence-row">
                <span>证据数量</span>
                <strong>{{ latestAiops?.evidence_count ?? 0 }}</strong>
                <small>来自 MCP 工具调用</small>
              </div>
              <div class="evidence-row">
                <span>统计</span>
                <strong>{{ aiops.total ?? 0 }} 个任务</strong>
                <small>{{ aiops.running ?? 0 }} running / {{ aiops.failed ?? 0 }} failed</small>
              </div>
            </div>
          </div>
        </article>

        <article class="panel">
          <div class="panel-header compact">
            <div>
              <span class="section-kicker">Health</span>
              <h2>系统健康</h2>
            </div>
            <ElButton @click="router.push({ name: 'system-health' })">详情</ElButton>
          </div>
          <div class="health-list">
            <div v-for="item in healthItems" :key="item.name" class="health-row">
              <span class="dot" :class="statusType(item.status)"></span>
              <strong>{{ item.name }}</strong>
              <span>{{ item.message }}</span>
              <small>{{ item.latency_ms ?? '-' }} ms</small>
            </div>
          </div>
          <p class="request-id">Request ID: {{ systemStore.requestId || '--' }}</p>
        </article>

        <article class="panel">
          <div class="panel-header compact">
            <div>
              <span class="section-kicker">Knowledge</span>
              <h2>知识库文档分布</h2>
            </div>
          </div>
          <VChart class="dashboard-chart" :option="knowledgeChartOption" autoresize />
        </article>

        <article class="panel">
          <div class="panel-header compact">
            <div>
              <span class="section-kicker">Agents</span>
              <h2>Agent 运行次数</h2>
            </div>
          </div>
          <VChart class="dashboard-chart" :option="agentChartOption" autoresize />
        </article>

        <article class="panel panel-wide">
          <div class="panel-header">
            <div>
              <span class="section-kicker">Agent Center</span>
              <h2>内置 Agent 应用</h2>
            </div>
            <ElButton @click="router.push({ name: 'agents' })">查看全部</ElButton>
          </div>
          <div class="agent-grid">
            <div v-for="agent in agents" :key="String(agent.code)" class="agent-card agent-green">
              <span class="agent-icon"></span>
              <h3>{{ agent.name }}</h3>
              <p>{{ agent.code }} · {{ agent.status }}</p>
              <div class="agent-stats">
                <span>{{ agent.run_count ?? 0 }} 次调用</span>
                <strong>{{ formatDate(String(agent.last_run_at ?? '')) }}</strong>
              </div>
            </div>
          </div>
        </article>

        <article class="panel">
          <div class="panel-header compact">
            <div>
              <span class="section-kicker">Tasks</span>
              <h2>最近任务</h2>
            </div>
            <ElButton @click="router.push({ name: 'tasks' })">任务中心</ElButton>
          </div>
          <div class="task-list">
            <div v-for="task in tasks" :key="task.id" class="task-row">
              <div class="task-title">
                <strong>{{ task.title }}</strong>
                <small>{{ task.task_type }} · {{ task.status }}</small>
              </div>
              <div class="task-progress">
                <span :style="{ width: `${task.progress}%` }"></span>
              </div>
            </div>
          </div>
        </article>

        <article class="panel">
          <div class="panel-header compact">
            <div>
              <span class="section-kicker">MCP Tools</span>
              <h2>最近工具调用</h2>
            </div>
            <ElButton @click="router.push({ name: 'tools' })">工具管理</ElButton>
          </div>
          <div class="tool-list">
            <div v-for="call in toolCalls" :key="`${call.tool_name}-${call.created_at}`" class="tool-row">
              <strong>{{ call.tool_name }}</strong>
              <span :class="call.status">{{ call.status }}</span>
              <small>{{ call.duration_ms ?? '-' }} ms</small>
            </div>
          </div>
        </article>
      </section>
    </section>
  </MainLayout>
</template>
