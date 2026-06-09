<script setup lang="ts">
import { Cpu, Refresh, VideoPlay } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'

import {
  createDiagnosis,
  getDiagnosis,
  listDiagnoses,
  runDiagnosis,
  type AIOpsDiagnosisDetail,
  type AIOpsDiagnosisItem,
} from '../../api/aiops'
import MainLayout from '../../layouts/MainLayout.vue'

const diagnoses = ref<AIOpsDiagnosisItem[]>([])
const selectedDiagnosis = ref<AIOpsDiagnosisDetail | null>(null)
const selectedDiagnosisId = ref('')
const loading = ref(false)
const detailLoading = ref(false)
const creating = ref(false)
const running = ref(false)
const activeStatuses = new Set(['queued', 'running'])
const terminalStatuses = new Set(['success', 'failed', 'canceled', 'timeout'])
let refreshTimer: number | undefined

const diagnosisForm = reactive({
  cluster: 'local',
  namespace: 'default',
  service_name: 'payment-api',
  alert_name: 'CPUHigh',
  time_range: [new Date(Date.now() - 60 * 60 * 1000), new Date()] as [Date, Date],
  problem_description: '支付接口延迟升高，部分请求返回 5xx。',
})

const evidenceItems = computed(() => selectedDiagnosis.value?.evidence ?? [])

async function loadDiagnoses() {
  loading.value = true
  try {
    const response = await listDiagnoses({ limit: 80 })
    diagnoses.value = response.data
    if (!selectedDiagnosisId.value && diagnoses.value.length) {
      selectedDiagnosisId.value = diagnoses.value[0].id
    }
    if (selectedDiagnosisId.value) {
      await openDiagnosis(selectedDiagnosisId.value)
    }
  } finally {
    loading.value = false
  }
}

async function openDiagnosis(taskId: string, options: { silent?: boolean } = {}) {
  selectedDiagnosisId.value = taskId
  if (!options.silent) {
    detailLoading.value = true
  }
  try {
    const response = await getDiagnosis(taskId)
    selectedDiagnosis.value = response.data
  } finally {
    if (!options.silent) {
      detailLoading.value = false
    }
  }
}

async function submitDiagnosis() {
  creating.value = true
  try {
    const [start, end] = diagnosisForm.time_range
    const response = await createDiagnosis({
      cluster: diagnosisForm.cluster || null,
      namespace: diagnosisForm.namespace || null,
      service_name: diagnosisForm.service_name,
      alert_name: diagnosisForm.alert_name,
      time_range: {
        start: start.toISOString(),
        end: end.toISOString(),
      },
      problem_description: diagnosisForm.problem_description || null,
    })
    selectedDiagnosis.value = response.data
    selectedDiagnosisId.value = response.data.id
    ElMessage.success('诊断任务已创建')
    await refreshListOnly()
  } finally {
    creating.value = false
  }
}

async function runSelectedDiagnosis() {
  if (!selectedDiagnosis.value) {
    return
  }
  running.value = true
  const taskId = selectedDiagnosis.value.id
  try {
    const response = await runDiagnosis(taskId)
    selectedDiagnosis.value = response.data
    ElMessage.success('诊断任务已入队')
    await refreshListOnly()
    await pollDiagnosisUntilTerminal(taskId)
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '诊断失败')
    if (selectedDiagnosisId.value) {
      await openDiagnosis(selectedDiagnosisId.value)
    }
  } finally {
    running.value = false
  }
}

async function refreshListOnly() {
  const response = await listDiagnoses({ limit: 80 })
  diagnoses.value = response.data
}

async function pollDiagnosisUntilTerminal(taskId: string) {
  for (let index = 0; index < 120; index += 1) {
    await sleep(3000)
    const response = await getDiagnosis(taskId)
    if (selectedDiagnosisId.value === taskId) {
      selectedDiagnosis.value = response.data
    }
    await refreshListOnly()
    if (terminalStatuses.has(response.data.status)) {
      if (response.data.status === 'success') {
        ElMessage.success('诊断完成')
      }
      return
    }
  }
}

async function refreshActiveDiagnosis() {
  if (!selectedDiagnosis.value || !activeStatuses.has(selectedDiagnosis.value.status)) {
    return
  }
  await openDiagnosis(selectedDiagnosis.value.id, { silent: true })
  await refreshListOnly()
}

function sleep(ms: number) {
  return new Promise((resolve) => window.setTimeout(resolve, ms))
}

function isActiveStatus(status: string) {
  return activeStatuses.has(status)
}

function statusType(status: string) {
  if (status === 'success') {
    return 'success'
  }
  if (status === 'failed' || status === 'timeout') {
    return 'danger'
  }
  if (status === 'running') {
    return 'warning'
  }
  if (status === 'queued') {
    return 'primary'
  }
  return 'info'
}

function progressStatus(status: string) {
  if (status === 'failed' || status === 'timeout') {
    return 'exception'
  }
  if (status === 'success') {
    return 'success'
  }
  return undefined
}

function eventType(status: string) {
  if (status === 'failed') {
    return 'danger'
  }
  if (['execute', 'evidence'].includes(status)) {
    return 'primary'
  }
  if (status === 'done') {
    return 'success'
  }
  return 'info'
}

function formatDate(value: string | null) {
  return value ? new Date(value).toLocaleString() : '-'
}

function formatJson(value: unknown) {
  return JSON.stringify(value ?? {}, null, 2)
}

function evidenceSummary(item: Record<string, unknown>) {
  return String(item.summary ?? item.title ?? '工具证据')
}

function evidencePayload(item: Record<string, unknown>) {
  return (item.payload && typeof item.payload === 'object' ? item.payload : {}) as Record<string, unknown>
}

function evidenceSource(item: Record<string, unknown>) {
  return String(evidencePayload(item).source ?? item.tool_name ?? 'unknown')
}

function evidenceSeverity(item: Record<string, unknown>) {
  return String(evidencePayload(item).severity ?? 'info')
}

onMounted(async () => {
  await loadDiagnoses()
  refreshTimer = window.setInterval(refreshActiveDiagnosis, 5000)
})

onUnmounted(() => {
  if (refreshTimer) {
    window.clearInterval(refreshTimer)
  }
})
</script>

<template>
  <MainLayout>
    <section v-loading="loading" class="aiops-diagnosis-grid">
      <aside class="management-panel aiops-task-panel">
        <div class="management-header">
          <div>
            <span class="section-kicker">AIOps</span>
            <h2>诊断任务</h2>
          </div>
          <ElButton :icon="Refresh" @click="loadDiagnoses" />
        </div>

        <ElForm label-position="top" class="diagnosis-create-form">
          <ElFormItem label="集群">
            <ElInput v-model.trim="diagnosisForm.cluster" />
          </ElFormItem>
          <ElFormItem label="命名空间">
            <ElInput v-model.trim="diagnosisForm.namespace" />
          </ElFormItem>
          <ElFormItem label="服务名">
            <ElInput v-model.trim="diagnosisForm.service_name" />
          </ElFormItem>
          <ElFormItem label="告警名">
            <ElInput v-model.trim="diagnosisForm.alert_name" />
          </ElFormItem>
          <ElFormItem label="时间范围">
            <ElDatePicker
              v-model="diagnosisForm.time_range"
              end-placeholder="结束"
              range-separator="至"
              start-placeholder="开始"
              type="datetimerange"
            />
          </ElFormItem>
          <ElFormItem label="问题描述">
            <ElInput v-model="diagnosisForm.problem_description" :rows="3" type="textarea" />
          </ElFormItem>
          <ElButton :loading="creating" type="primary" @click="submitDiagnosis">创建诊断</ElButton>
        </ElForm>

        <ElDivider />

        <div class="aiops-task-list">
          <button
            v-for="item in diagnoses"
            :key="item.id"
            class="aiops-task-card"
            :class="{ active: item.id === selectedDiagnosisId }"
            type="button"
            @click="openDiagnosis(item.id)"
          >
            <span>{{ item.service_name }}</span>
            <strong>{{ item.alert_name }}</strong>
            <small>{{ item.cluster || '-' }} / {{ item.namespace || '-' }}</small>
            <small>{{ formatDate(item.created_at) }}</small>
            <ElTag :type="statusType(item.status)" size="small">{{ item.status }}</ElTag>
          </button>
        </div>
      </aside>

      <section v-if="selectedDiagnosis" v-loading="detailLoading" class="management-panel aiops-detail-panel">
        <div class="management-header">
          <div>
            <span class="section-kicker">{{ selectedDiagnosis.service_name }}</span>
            <h2>{{ selectedDiagnosis.alert_name }}</h2>
          </div>
          <div class="header-actions">
            <ElTag :type="statusType(selectedDiagnosis.status)">{{ selectedDiagnosis.status }}</ElTag>
            <ElButton
              :disabled="isActiveStatus(selectedDiagnosis.status)"
              :icon="VideoPlay"
              :loading="running"
              type="primary"
              @click="runSelectedDiagnosis"
            >
              {{ isActiveStatus(selectedDiagnosis.status) ? '诊断进行中' : '运行诊断' }}
            </ElButton>
          </div>
        </div>

        <ElProgress
          :percentage="selectedDiagnosis.progress"
          :status="progressStatus(selectedDiagnosis.status)"
          class="diagnosis-progress"
        />

        <div class="diagnosis-summary-grid">
          <div>
            <span>状态</span>
            <strong>{{ selectedDiagnosis.status }}</strong>
          </div>
          <div>
            <span>集群</span>
            <strong>{{ selectedDiagnosis.cluster || '-' }}</strong>
          </div>
          <div>
            <span>命名空间</span>
            <strong>{{ selectedDiagnosis.namespace || '-' }}</strong>
          </div>
          <div>
            <span>架构</span>
            <strong>Plan-Execute-Replan</strong>
          </div>
          <div>
            <span>证据</span>
            <strong>{{ evidenceItems.length }}</strong>
          </div>
          <div>
            <span>创建时间</span>
            <strong>{{ formatDate(selectedDiagnosis.created_at) }}</strong>
          </div>
          <div>
            <span>Worker Job</span>
            <strong>{{ selectedDiagnosis.worker_job_id || '-' }}</strong>
          </div>
          <div>
            <span>入队时间</span>
            <strong>{{ formatDate(selectedDiagnosis.queued_at) }}</strong>
          </div>
          <div>
            <span>开始时间</span>
            <strong>{{ formatDate(selectedDiagnosis.started_at) }}</strong>
          </div>
          <div>
            <span>完成时间</span>
            <strong>{{ formatDate(selectedDiagnosis.completed_at) }}</strong>
          </div>
        </div>

        <ElAlert v-if="selectedDiagnosis.error_message" :closable="false" type="error">
          <template #title>{{ selectedDiagnosis.error_message }}</template>
        </ElAlert>

        <section class="aiops-section">
          <div class="management-header compact">
            <div>
              <span class="section-kicker">Events</span>
              <h2>执行轨迹</h2>
            </div>
          </div>
          <ElTimeline>
            <ElTimelineItem
              v-for="event in selectedDiagnosis.events"
              :key="event.id"
              :timestamp="formatDate(event.created_at)"
              :type="eventType(event.event_type)"
            >
              <div class="event-body">
                <strong>{{ event.sequence }}. {{ event.title }}</strong>
                <small>{{ event.event_type }}</small>
                <pre>{{ formatJson(event.detail) }}</pre>
              </div>
            </ElTimelineItem>
          </ElTimeline>
        </section>

        <section class="aiops-section">
          <div class="management-header compact">
            <div>
              <span class="section-kicker">Evidence</span>
              <h2>工具证据</h2>
            </div>
          </div>
          <div class="evidence-chip-list">
            <div v-for="item in evidenceItems" :key="String(item.step_id)" class="evidence-chip">
              <Cpu />
              <div>
                <strong>{{ item.title }}</strong>
                <span>{{ evidenceSummary(item) }}</span>
                <small>{{ evidenceSource(item) }} · {{ evidenceSeverity(item) }}</small>
              </div>
            </div>
          </div>
        </section>

        <section class="aiops-section">
          <div class="management-header compact">
            <div>
              <span class="section-kicker">Report</span>
              <h2>诊断报告</h2>
            </div>
          </div>
          <pre class="report-box">{{ selectedDiagnosis.report || '运行诊断后生成报告。' }}</pre>
        </section>
      </section>
    </section>
  </MainLayout>
</template>
