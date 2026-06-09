<script setup lang="ts">
import { ChatLineRound, Check, Close, Download, Plus, Refresh, VideoPlay } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import {
  addIncidentComment,
  closeIncident,
  createIncident,
  diagnoseIncident,
  fetchIncidentReportMarkdown,
  getIncident,
  listIncidentsPage,
  resolveIncident,
  updateIncident,
  type IncidentDetail,
  type IncidentItem,
} from '../../api/incidents'
import MainLayout from '../../layouts/MainLayout.vue'

const router = useRouter()
const incidents = ref<IncidentItem[]>([])
const selectedIncident = ref<IncidentDetail | null>(null)
const selectedIncidentId = ref('')
const loading = ref(false)
const detailLoading = ref(false)
const creating = ref(false)
const diagnosing = ref(false)
const commenting = ref(false)
const resolving = ref(false)
const closing = ref(false)
const exporting = ref(false)
const createDialogVisible = ref(false)
const commentBody = ref('')
const filters = reactive({
  status: '',
  severity: '',
  service_name: '',
})
const pagination = reactive({
  page: 1,
  page_size: 20,
  total: 0,
})
const incidentForm = reactive({
  title: '',
  severity: 'warning',
  cluster: 'local',
  namespace: 'default',
  service_name: 'payment-api',
  alert_name: 'CPUHigh',
  time_range: [new Date(Date.now() - 60 * 60 * 1000), new Date()] as [Date, Date],
  description: '支付接口延迟升高，部分请求返回 5xx。',
})
let refreshTimer: number | undefined

const evidenceItems = computed(() => selectedIncident.value?.evidence ?? [])
const eventItems = computed(() => selectedIncident.value?.events ?? [])
const commentItems = computed(() => selectedIncident.value?.comments ?? [])
const archivedStatuses = new Set(['resolved', 'closed'])

async function loadIncidents(options: { silent?: boolean } = {}) {
  if (!options.silent) {
    loading.value = true
  }
  try {
    const response = await listIncidentsPage({
      status: filters.status || undefined,
      severity: filters.severity || undefined,
      service_name: filters.service_name || undefined,
      page: pagination.page,
      page_size: pagination.page_size,
    })
    incidents.value = response.data.items
    pagination.page = response.data.meta.page
    pagination.page_size = response.data.meta.page_size
    pagination.total = response.data.meta.total
    if (selectedIncidentId.value && !incidents.value.some((item) => item.id === selectedIncidentId.value)) {
      selectedIncidentId.value = incidents.value[0]?.id ?? ''
      selectedIncident.value = null
    }
    if (!selectedIncidentId.value && incidents.value.length) {
      selectedIncidentId.value = incidents.value[0].id
    }
    if (selectedIncidentId.value) {
      await openIncident(selectedIncidentId.value, { silent: options.silent })
    }
  } finally {
    if (!options.silent) {
      loading.value = false
    }
  }
}

function resetAndLoadIncidents() {
  pagination.page = 1
  void loadIncidents()
}

function handlePageChange(page: number) {
  pagination.page = page
  void loadIncidents()
}

function handlePageSizeChange(pageSize: number) {
  pagination.page = 1
  pagination.page_size = pageSize
  void loadIncidents()
}

async function openIncident(incidentId: string, options: { silent?: boolean } = {}) {
  selectedIncidentId.value = incidentId
  if (!options.silent) {
    detailLoading.value = true
  }
  try {
    const response = await getIncident(incidentId)
    selectedIncident.value = response.data
  } finally {
    if (!options.silent) {
      detailLoading.value = false
    }
  }
}

async function submitIncident() {
  creating.value = true
  try {
    const [start, end] = incidentForm.time_range
    const response = await createIncident({
      title: incidentForm.title || null,
      severity: incidentForm.severity,
      cluster: incidentForm.cluster || null,
      namespace: incidentForm.namespace || null,
      service_name: incidentForm.service_name,
      alert_name: incidentForm.alert_name,
      time_range: { start: start.toISOString(), end: end.toISOString() },
      description: incidentForm.description || null,
      labels: {},
      source: 'manual',
    })
    selectedIncident.value = response.data
    selectedIncidentId.value = response.data.id
    createDialogVisible.value = false
    ElMessage.success('Incident 已创建')
    await loadIncidents({ silent: true })
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '创建 Incident 失败')
  } finally {
    creating.value = false
  }
}

async function runDiagnosis() {
  if (!selectedIncident.value || selectedIncident.value.status === 'diagnosing' || archivedStatuses.has(selectedIncident.value.status)) {
    return
  }
  diagnosing.value = true
  try {
    const response = await diagnoseIncident(selectedIncident.value.id)
    selectedIncident.value.status = 'diagnosing'
    selectedIncident.value.current_diagnosis_task_id = response.data.task_id
    ElMessage.success(response.data.message)
    await refreshSelectedIncident()
    await loadIncidents({ silent: true })
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '诊断任务提交失败')
  } finally {
    diagnosing.value = false
  }
}

async function addComment() {
  if (!selectedIncident.value || !commentBody.value.trim()) {
    return
  }
  commenting.value = true
  try {
    await addIncidentComment(selectedIncident.value.id, commentBody.value.trim())
    commentBody.value = ''
    ElMessage.success('备注已添加')
    await refreshSelectedIncident()
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '添加备注失败')
  } finally {
    commenting.value = false
  }
}

async function markMitigating() {
  const incident = selectedIncident.value
  if (!incident || !canMarkMitigating()) {
    return
  }
  const response = await updateIncident(incident.id, { status: 'mitigating' })
  selectedIncident.value = response.data
  await loadIncidents({ silent: true })
}

async function markResolved() {
  const incident = selectedIncident.value
  if (!incident || !canResolveIncident()) {
    return
  }
  resolving.value = true
  try {
    const response = await resolveIncident(incident.id, {
      root_cause: incident.root_cause,
      resolution_summary: incident.resolution_summary,
    })
    selectedIncident.value = response.data
    await loadIncidents({ silent: true })
    ElMessage.success('Incident 已标记解决')
  } finally {
    resolving.value = false
  }
}

async function markClosed() {
  const incident = selectedIncident.value
  if (!incident || !canCloseIncident()) {
    return
  }
  closing.value = true
  try {
    const response = await closeIncident(incident.id)
    selectedIncident.value = response.data
    await loadIncidents({ silent: true })
    ElMessage.success('Incident 已关闭')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '关闭 Incident 失败')
  } finally {
    closing.value = false
  }
}

async function saveReview() {
  if (!selectedIncident.value) {
    return
  }
  const response = await updateIncident(selectedIncident.value.id, {
    impact_summary: selectedIncident.value.impact_summary,
    root_cause: selectedIncident.value.root_cause,
    resolution_summary: selectedIncident.value.resolution_summary,
  })
  selectedIncident.value = response.data
  await loadIncidents({ silent: true })
  ElMessage.success('复盘信息已保存')
}

async function exportReport() {
  if (!selectedIncident.value) {
    return
  }
  exporting.value = true
  try {
    const blob = await fetchIncidentReportMarkdown(selectedIncident.value.id)
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `incident-${selectedIncident.value.id}.md`
    anchor.click()
    URL.revokeObjectURL(url)
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '导出失败')
  } finally {
    exporting.value = false
  }
}

async function refreshSelectedIncident() {
  if (selectedIncidentId.value) {
    await openIncident(selectedIncidentId.value, { silent: true })
  }
}

async function autoRefresh() {
  if (selectedIncident.value?.status === 'diagnosing') {
    await loadIncidents({ silent: true })
  }
}

function goTaskCenter() {
  if (!selectedIncident.value?.current_diagnosis_task_id) {
    return
  }
  router.push({ name: 'tasks' })
}

function canDiagnoseIncident() {
  return Boolean(selectedIncident.value && selectedIncident.value.status !== 'diagnosing' && !archivedStatuses.has(selectedIncident.value.status))
}

function canMarkMitigating() {
  return Boolean(selectedIncident.value && !['diagnosing', 'resolved', 'closed'].includes(selectedIncident.value.status))
}

function canResolveIncident() {
  return Boolean(selectedIncident.value && !['resolved', 'closed'].includes(selectedIncident.value.status))
}

function canCloseIncident() {
  return Boolean(selectedIncident.value && !archivedStatuses.has(selectedIncident.value.status))
}

function formatDate(value: string | null) {
  return value ? new Date(value).toLocaleString() : '-'
}

function statusType(status: string) {
  if (status === 'resolved' || status === 'closed') {
    return 'success'
  }
  if (status === 'diagnosing') {
    return 'warning'
  }
  if (status === 'mitigating') {
    return 'primary'
  }
  return 'info'
}

function severityType(severity: string) {
  if (severity === 'critical') {
    return 'danger'
  }
  if (severity === 'warning') {
    return 'warning'
  }
  return 'info'
}

function eventType(eventTypeValue: string) {
  if (eventTypeValue.includes('failed')) {
    return 'danger'
  }
  if (eventTypeValue.includes('completed') || eventTypeValue === 'resolved' || eventTypeValue === 'closed') {
    return 'success'
  }
  if (eventTypeValue.includes('queued') || eventTypeValue === 'diagnosis_completed') {
    return 'primary'
  }
  return 'info'
}

function formatJson(value: unknown) {
  return JSON.stringify(value ?? {}, null, 2)
}

onMounted(async () => {
  await loadIncidents()
  refreshTimer = window.setInterval(autoRefresh, 5000)
})

onUnmounted(() => {
  if (refreshTimer) {
    window.clearInterval(refreshTimer)
  }
})
</script>

<template>
  <MainLayout>
    <section v-loading="loading" class="incident-workbench">
      <aside class="management-panel incident-list-panel">
        <div class="management-header">
          <div>
            <span class="section-kicker">Incidents</span>
            <h2>事件中心</h2>
          </div>
          <div class="header-actions">
            <ElButton :icon="Refresh" @click="loadIncidents()" />
            <ElButton :icon="Plus" type="primary" @click="createDialogVisible = true" />
          </div>
        </div>

        <div class="incident-filter-bar">
          <ElSelect v-model="filters.status" clearable placeholder="状态" @change="resetAndLoadIncidents">
            <ElOption label="open" value="open" />
            <ElOption label="diagnosing" value="diagnosing" />
            <ElOption label="mitigating" value="mitigating" />
            <ElOption label="resolved" value="resolved" />
            <ElOption label="closed" value="closed" />
          </ElSelect>
          <ElSelect v-model="filters.severity" clearable placeholder="级别" @change="resetAndLoadIncidents">
            <ElOption label="critical" value="critical" />
            <ElOption label="warning" value="warning" />
            <ElOption label="info" value="info" />
          </ElSelect>
          <ElInput v-model.trim="filters.service_name" clearable placeholder="服务名" @change="resetAndLoadIncidents" />
        </div>

        <div class="incident-list">
          <button
            v-for="incident in incidents"
            :key="incident.id"
            class="incident-card"
            :class="{ active: incident.id === selectedIncidentId }"
            type="button"
            @click="openIncident(incident.id)"
          >
            <span>{{ incident.service_name }} / {{ incident.alert_name }}</span>
            <strong>{{ incident.title }}</strong>
            <small>{{ formatDate(incident.created_at) }}</small>
            <div>
              <ElTag :type="severityType(incident.severity)" size="small">{{ incident.severity }}</ElTag>
              <ElTag :type="statusType(incident.status)" size="small">{{ incident.status }}</ElTag>
            </div>
          </button>
        </div>
        <ElPagination
          v-model:current-page="pagination.page"
          v-model:page-size="pagination.page_size"
          class="table-pagination compact"
          layout="total, sizes, prev, pager, next"
          :page-sizes="[10, 20, 50]"
          :total="pagination.total"
          @current-change="handlePageChange"
          @size-change="handlePageSizeChange"
        />
      </aside>

      <section v-if="selectedIncident" v-loading="detailLoading" class="management-panel incident-detail-panel">
        <div class="management-header">
          <div>
            <span class="section-kicker">{{ selectedIncident.service_name }}</span>
            <h2>{{ selectedIncident.title }}</h2>
          </div>
          <div class="header-actions">
            <ElTag :type="severityType(selectedIncident.severity)">{{ selectedIncident.severity }}</ElTag>
            <ElTag :type="statusType(selectedIncident.status)">{{ selectedIncident.status }}</ElTag>
            <ElButton
              :disabled="!canDiagnoseIncident()"
              :icon="VideoPlay"
              :loading="diagnosing"
              type="primary"
              @click="runDiagnosis"
            >
              运行诊断
            </ElButton>
            <ElButton :icon="Download" :loading="exporting" @click="exportReport">导出</ElButton>
          </div>
        </div>

        <div class="incident-summary-grid">
          <div>
            <span>集群</span>
            <strong>{{ selectedIncident.cluster || '-' }}</strong>
          </div>
          <div>
            <span>命名空间</span>
            <strong>{{ selectedIncident.namespace || '-' }}</strong>
          </div>
          <div>
            <span>当前诊断任务</span>
            <strong>{{ selectedIncident.current_diagnosis_task_id || '-' }}</strong>
          </div>
          <div>
            <span>证据</span>
            <strong>{{ evidenceItems.length }}</strong>
          </div>
          <div>
            <span>创建时间</span>
            <strong>{{ formatDate(selectedIncident.created_at) }}</strong>
          </div>
          <div>
            <span>更新时间</span>
            <strong>{{ formatDate(selectedIncident.updated_at) }}</strong>
          </div>
        </div>

        <section class="incident-section">
          <div class="incident-action-row">
            <ElButton :disabled="!canMarkMitigating()" :icon="VideoPlay" @click="markMitigating">处理中</ElButton>
            <ElButton
              :disabled="!canResolveIncident()"
              :icon="Check"
              :loading="resolving"
              type="success"
              @click="markResolved"
            >
              已解决
            </ElButton>
            <ElButton v-if="canCloseIncident()" :icon="Close" :loading="closing" @click="markClosed">关闭</ElButton>
            <ElButton :disabled="!selectedIncident.current_diagnosis_task_id" @click="goTaskCenter">任务中心</ElButton>
          </div>
        </section>

        <ElTabs>
          <ElTabPane label="时间线">
            <ElTimeline>
              <ElTimelineItem
                v-for="event in eventItems"
                :key="event.id"
                :timestamp="formatDate(event.created_at)"
                :type="eventType(event.event_type)"
              >
                <div class="event-body">
                  <strong>{{ event.title }}</strong>
                  <small>{{ event.event_type }}</small>
                  <pre>{{ formatJson(event.detail) }}</pre>
                </div>
              </ElTimelineItem>
            </ElTimeline>
          </ElTabPane>
          <ElTabPane label="证据">
            <div class="incident-evidence-grid">
              <article v-for="item in evidenceItems" :key="item.id" class="incident-evidence-card">
                <div>
                  <ElTag :type="severityType(item.severity)" size="small">{{ item.severity }}</ElTag>
                  <ElTag size="small">{{ item.source }}</ElTag>
                </div>
                <strong>{{ item.title }}</strong>
                <p>{{ item.summary || '-' }}</p>
                <small>confidence {{ item.confidence }}%</small>
                <ElCollapse>
                  <ElCollapseItem title="Payload">
                    <pre class="json-preview">{{ formatJson(item.payload) }}</pre>
                  </ElCollapseItem>
                </ElCollapse>
              </article>
            </div>
          </ElTabPane>
          <ElTabPane label="备注">
            <div class="incident-comment-box">
              <ElInput v-model="commentBody" :rows="3" type="textarea" />
              <ElButton :icon="ChatLineRound" :loading="commenting" type="primary" @click="addComment">添加备注</ElButton>
            </div>
            <div class="incident-comments">
              <article v-for="comment in commentItems" :key="comment.id">
                <p>{{ comment.body }}</p>
                <small>{{ formatDate(comment.created_at) }} / {{ comment.created_by || '-' }}</small>
              </article>
            </div>
          </ElTabPane>
          <ElTabPane label="复盘">
            <ElForm label-position="top" class="incident-review-form">
              <ElFormItem label="影响范围">
                <ElInput v-model="selectedIncident.impact_summary" :rows="2" type="textarea" />
              </ElFormItem>
              <ElFormItem label="根因">
                <ElInput v-model="selectedIncident.root_cause" :rows="2" type="textarea" />
              </ElFormItem>
              <ElFormItem label="处置摘要">
                <ElInput v-model="selectedIncident.resolution_summary" :rows="2" type="textarea" />
              </ElFormItem>
              <ElButton type="primary" @click="saveReview">保存复盘</ElButton>
            </ElForm>
          </ElTabPane>
        </ElTabs>
      </section>
    </section>

    <ElDialog v-model="createDialogVisible" width="720px" title="创建 Incident">
      <ElForm label-position="top" class="incident-create-form">
        <ElFormItem label="标题">
          <ElInput v-model.trim="incidentForm.title" />
        </ElFormItem>
        <div class="server-form-grid">
          <ElFormItem label="严重级别">
            <ElSelect v-model="incidentForm.severity">
              <ElOption label="critical" value="critical" />
              <ElOption label="warning" value="warning" />
              <ElOption label="info" value="info" />
            </ElSelect>
          </ElFormItem>
          <ElFormItem label="集群">
            <ElInput v-model.trim="incidentForm.cluster" />
          </ElFormItem>
          <ElFormItem label="命名空间">
            <ElInput v-model.trim="incidentForm.namespace" />
          </ElFormItem>
        </div>
        <div class="server-form-grid">
          <ElFormItem label="服务名">
            <ElInput v-model.trim="incidentForm.service_name" />
          </ElFormItem>
          <ElFormItem label="告警名">
            <ElInput v-model.trim="incidentForm.alert_name" />
          </ElFormItem>
          <ElFormItem label="时间范围">
            <ElDatePicker
              v-model="incidentForm.time_range"
              end-placeholder="结束"
              range-separator="至"
              start-placeholder="开始"
              type="datetimerange"
            />
          </ElFormItem>
        </div>
        <ElFormItem label="描述">
          <ElInput v-model="incidentForm.description" :rows="3" type="textarea" />
        </ElFormItem>
      </ElForm>
      <template #footer>
        <ElButton @click="createDialogVisible = false">取消</ElButton>
        <ElButton :loading="creating" type="primary" @click="submitIncident">创建</ElButton>
      </template>
    </ElDialog>
  </MainLayout>
</template>
