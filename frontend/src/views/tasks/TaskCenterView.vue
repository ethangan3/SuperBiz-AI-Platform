<script setup lang="ts">
import { CircleClose, Refresh, VideoPlay, View } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { onMounted, onUnmounted, reactive, ref } from 'vue'

import {
  cancelTask,
  getTaskDetail,
  listTasksPage,
  retryTask,
  type TaskDetailItem,
  type TaskListItem,
} from '../../api/tasks'
import MainLayout from '../../layouts/MainLayout.vue'

const tasks = ref<TaskListItem[]>([])
const selectedTask = ref<TaskDetailItem | null>(null)
const loading = ref(false)
const detailLoading = ref(false)
const detailDrawerVisible = ref(false)
const retryingId = ref('')
const cancelingId = ref('')
const filters = reactive({
  source: '',
  task_type: '',
  status: '',
})
const pagination = reactive({
  page: 1,
  page_size: 20,
  total: 0,
})

const activeStatuses = new Set(['pending', 'queued', 'running'])
const retryableStatuses = new Set(['failed', 'timeout', 'canceled'])
let refreshTimer: number | undefined

async function loadTasks(options: { silent?: boolean } = {}) {
  if (!options.silent) {
    loading.value = true
  }
  try {
    const response = await listTasksPage({
      source: filters.source || undefined,
      task_type: filters.task_type || undefined,
      status: filters.status || undefined,
      page: pagination.page,
      page_size: pagination.page_size,
    })
    tasks.value = response.data.items
    pagination.page = response.data.meta.page
    pagination.page_size = response.data.meta.page_size
    pagination.total = response.data.meta.total
  } finally {
    if (!options.silent) {
      loading.value = false
    }
  }
}

function resetAndLoadTasks() {
  pagination.page = 1
  void loadTasks()
}

function handlePageChange(page: number) {
  pagination.page = page
  void loadTasks()
}

function handlePageSizeChange(pageSize: number) {
  pagination.page = 1
  pagination.page_size = pageSize
  void loadTasks()
}

async function openTaskDetail(row: TaskListItem) {
  detailDrawerVisible.value = true
  await loadTaskDetail(row.source, row.id)
}

async function loadTaskDetail(source: string, taskId: string, options: { silent?: boolean } = {}) {
  if (!options.silent) {
    detailLoading.value = true
  }
  try {
    const response = await getTaskDetail(source, taskId)
    selectedTask.value = response.data
  } finally {
    if (!options.silent) {
      detailLoading.value = false
    }
  }
}

async function refreshSelectedTask(options: { silent?: boolean } = {}) {
  if (!selectedTask.value) {
    return
  }
  await loadTaskDetail(selectedTask.value.source, selectedTask.value.id, options)
}

async function handleRetry(row: TaskListItem) {
  if (row.source === 'mcp') {
    ElMessage.warning('MCP 同步任务请在工具接入页面重新发起')
    return
  }
  retryingId.value = row.id
  try {
    const response = await retryTask(row.source, row.id)
    ElMessage.success(response.data.message)
    await loadTasks()
    if (selectedTask.value?.id === row.id) {
      await refreshSelectedTask({ silent: true })
    }
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '重试失败')
  } finally {
    retryingId.value = ''
  }
}

async function handleCancel(row: TaskListItem) {
  cancelingId.value = row.id
  try {
    const response = await cancelTask(row.source, row.id)
    ElMessage.success(response.data.message)
    await loadTasks()
    if (selectedTask.value?.id === row.id) {
      await refreshSelectedTask({ silent: true })
    }
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '取消失败')
  } finally {
    cancelingId.value = ''
  }
}

async function autoRefreshActiveTasks() {
  const shouldRefresh =
    tasks.value.some((task) => isActiveStatus(task.status)) ||
    Boolean(selectedTask.value && isActiveStatus(selectedTask.value.status))
  if (!shouldRefresh) {
    return
  }
  await loadTasks({ silent: true })
  if (detailDrawerVisible.value && selectedTask.value) {
    await refreshSelectedTask({ silent: true })
  }
}

function isActiveStatus(status: string) {
  return activeStatuses.has(status)
}

function canCancel(row: TaskListItem) {
  return isActiveStatus(row.status)
}

function canRetry(row: TaskListItem) {
  return retryableStatuses.has(row.status) && row.source !== 'mcp'
}

function formatDate(value: string | null | undefined) {
  return value ? new Date(value).toLocaleString() : '-'
}

function formatSeconds(value: number | null | undefined) {
  return value ? `${value}s` : '-'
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

function timelineType(eventType: string, level: string) {
  if (level === 'error' || eventType.includes('failed')) {
    return 'danger'
  }
  if (level === 'warn' || eventType.includes('cancel')) {
    return 'warning'
  }
  if (eventType.includes('done') || eventType.includes('success')) {
    return 'success'
  }
  if (eventType.includes('start') || eventType.includes('queued')) {
    return 'primary'
  }
  return 'info'
}

function resultText(row: TaskListItem) {
  if (row.result?.chunk_count) {
    return `chunks ${row.result.chunk_count}`
  }
  if (row.result?.synced_count !== undefined) {
    return `同步 ${row.result.synced_count} 个工具`
  }
  if (row.result?.evidence_count !== undefined) {
    return `证据 ${row.result.evidence_count}`
  }
  if (row.error_message) {
    return row.error_message
  }
  return '-'
}

function formatJson(value: unknown) {
  return JSON.stringify(value ?? {}, null, 2)
}

onMounted(async () => {
  await loadTasks()
  refreshTimer = window.setInterval(autoRefreshActiveTasks, 5000)
})

onUnmounted(() => {
  if (refreshTimer) {
    window.clearInterval(refreshTimer)
  }
})
</script>

<template>
  <MainLayout>
    <section class="management-panel">
      <div class="management-header">
        <div>
          <span class="section-kicker">Tasks</span>
          <h2>统一任务中心</h2>
        </div>
        <ElButton :icon="Refresh" :loading="loading" @click="loadTasks()">刷新</ElButton>
      </div>

      <div class="task-filter-bar">
        <ElSelect v-model="filters.source" clearable placeholder="来源">
          <ElOption label="文档任务" value="task" />
          <ElOption label="AIOps 诊断" value="aiops" />
          <ElOption label="MCP 同步" value="mcp" />
        </ElSelect>
        <ElSelect v-model="filters.task_type" clearable placeholder="任务类型">
          <ElOption label="document_index" value="document_index" />
          <ElOption label="rag_evaluation" value="rag_evaluation" />
          <ElOption label="aiops_diagnosis" value="aiops_diagnosis" />
          <ElOption label="mcp_tool_sync" value="mcp_tool_sync" />
        </ElSelect>
        <ElSelect v-model="filters.status" clearable placeholder="状态">
          <ElOption label="pending" value="pending" />
          <ElOption label="queued" value="queued" />
          <ElOption label="running" value="running" />
          <ElOption label="success" value="success" />
          <ElOption label="failed" value="failed" />
          <ElOption label="canceled" value="canceled" />
          <ElOption label="timeout" value="timeout" />
        </ElSelect>
        <ElButton type="primary" @click="resetAndLoadTasks">应用筛选</ElButton>
      </div>

      <ElTable v-loading="loading" :data="tasks" border @row-dblclick="openTaskDetail">
        <ElTableColumn label="任务" prop="title" min-width="250" show-overflow-tooltip />
        <ElTableColumn label="来源" prop="source" width="110" />
        <ElTableColumn label="类型" prop="task_type" width="150" />
        <ElTableColumn label="状态" width="110">
          <template #default="{ row }">
            <ElTag :type="statusType(row.status)">{{ row.status }}</ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn label="进度" min-width="180">
          <template #default="{ row }">
            <ElProgress :percentage="row.progress" :status="progressStatus(row.status)" />
          </template>
        </ElTableColumn>
        <ElTableColumn label="Worker Job" prop="worker_job_id" min-width="210" show-overflow-tooltip />
        <ElTableColumn label="结果" min-width="200" show-overflow-tooltip>
          <template #default="{ row }">
            <ElText :type="row.error_message ? 'danger' : undefined">{{ resultText(row) }}</ElText>
          </template>
        </ElTableColumn>
        <ElTableColumn label="入队时间" min-width="180">
          <template #default="{ row }">{{ formatDate(row.queued_at) }}</template>
        </ElTableColumn>
        <ElTableColumn label="完成时间" min-width="180">
          <template #default="{ row }">{{ formatDate(row.completed_at) }}</template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="240" fixed="right">
          <template #default="{ row }">
            <div class="table-action-row">
              <ElButton :icon="View" size="small" @click="openTaskDetail(row)">详情</ElButton>
              <ElButton
                v-if="canCancel(row)"
                :icon="CircleClose"
                :loading="cancelingId === row.id"
                size="small"
                type="warning"
                @click="handleCancel(row)"
              >
                取消
              </ElButton>
              <ElButton
                v-if="canRetry(row)"
                :icon="VideoPlay"
                :loading="retryingId === row.id"
                size="small"
                type="primary"
                @click="handleRetry(row)"
              >
                重试
              </ElButton>
            </div>
          </template>
        </ElTableColumn>
      </ElTable>
      <ElPagination
        v-model:current-page="pagination.page"
        v-model:page-size="pagination.page_size"
        class="table-pagination"
        layout="total, sizes, prev, pager, next"
        :page-sizes="[10, 20, 50, 100]"
        :total="pagination.total"
        @current-change="handlePageChange"
        @size-change="handlePageSizeChange"
      />
    </section>

    <ElDrawer v-model="detailDrawerVisible" size="min(920px, 92vw)" class="task-detail-drawer" :with-header="false">
      <div v-if="selectedTask" v-loading="detailLoading" class="task-detail-shell">
        <div class="management-header">
          <div>
            <span class="section-kicker">{{ selectedTask.source }} / {{ selectedTask.task_type }}</span>
            <h2>{{ selectedTask.title }}</h2>
          </div>
          <div class="task-drawer-actions">
            <ElTag :type="statusType(selectedTask.status)">{{ selectedTask.status }}</ElTag>
            <ElButton :icon="Refresh" @click="refreshSelectedTask()">刷新</ElButton>
            <ElButton
              v-if="canCancel(selectedTask)"
              :icon="CircleClose"
              :loading="cancelingId === selectedTask.id"
              type="warning"
              @click="handleCancel(selectedTask)"
            >
              取消
            </ElButton>
            <ElButton
              v-if="canRetry(selectedTask)"
              :icon="VideoPlay"
              :loading="retryingId === selectedTask.id"
              type="primary"
              @click="handleRetry(selectedTask)"
            >
              重试
            </ElButton>
          </div>
        </div>

        <ElProgress :percentage="selectedTask.progress" :status="progressStatus(selectedTask.status)" />

        <ElDescriptions :column="2" border class="task-detail-section">
          <ElDescriptionsItem label="任务 ID">{{ selectedTask.id }}</ElDescriptionsItem>
          <ElDescriptionsItem label="Worker Job">{{ selectedTask.worker_job_id || '-' }}</ElDescriptionsItem>
          <ElDescriptionsItem label="创建人">{{ selectedTask.created_by || '-' }}</ElDescriptionsItem>
          <ElDescriptionsItem label="超时时间">{{ formatSeconds(selectedTask.timeout_seconds) }}</ElDescriptionsItem>
          <ElDescriptionsItem label="创建时间">{{ formatDate(selectedTask.created_at) }}</ElDescriptionsItem>
          <ElDescriptionsItem label="入队时间">{{ formatDate(selectedTask.queued_at) }}</ElDescriptionsItem>
          <ElDescriptionsItem label="开始时间">{{ formatDate(selectedTask.started_at) }}</ElDescriptionsItem>
          <ElDescriptionsItem label="完成时间">{{ formatDate(selectedTask.completed_at) }}</ElDescriptionsItem>
          <ElDescriptionsItem label="取消请求">{{ formatDate(selectedTask.cancel_requested_at) }}</ElDescriptionsItem>
          <ElDescriptionsItem label="错误">{{ selectedTask.error_message || '-' }}</ElDescriptionsItem>
        </ElDescriptions>

        <ElTabs class="task-detail-tabs">
          <ElTabPane label="数据" name="payload">
            <div class="task-json-stack">
              <section>
                <h3>Payload</h3>
                <pre class="json-preview">{{ formatJson(selectedTask.payload) }}</pre>
              </section>
              <section>
                <h3>Result</h3>
                <pre class="json-preview">{{ formatJson(selectedTask.result) }}</pre>
              </section>
            </div>
          </ElTabPane>
          <ElTabPane label="事件" name="events">
            <ElEmpty v-if="!selectedTask.events.length" description="暂无事件" />
            <ElTimeline v-else>
              <ElTimelineItem
                v-for="event in selectedTask.events"
                :key="event.id"
                :timestamp="formatDate(event.created_at)"
                :type="timelineType(event.event_type, event.level)"
              >
                <div class="event-body">
                  <strong>{{ event.sequence }}. {{ event.title }}</strong>
                  <small>{{ event.event_type }} / {{ event.level }}</small>
                  <p v-if="event.message">{{ event.message }}</p>
                  <pre>{{ formatJson(event.detail) }}</pre>
                </div>
              </ElTimelineItem>
            </ElTimeline>
          </ElTabPane>
          <ElTabPane label="日志" name="logs">
            <ElTable :data="selectedTask.logs" border>
              <ElTableColumn label="级别" width="100">
                <template #default="{ row }">
                  <ElTag :type="row.level === 'error' ? 'danger' : row.level === 'warn' ? 'warning' : 'info'">
                    {{ row.level }}
                  </ElTag>
                </template>
              </ElTableColumn>
              <ElTableColumn label="消息" prop="message" min-width="260" show-overflow-tooltip />
              <ElTableColumn label="时间" width="180">
                <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
              </ElTableColumn>
              <ElTableColumn type="expand">
                <template #default="{ row }">
                  <pre class="json-preview">{{ formatJson(row.detail) }}</pre>
                </template>
              </ElTableColumn>
            </ElTable>
          </ElTabPane>
        </ElTabs>
      </div>
    </ElDrawer>
  </MainLayout>
</template>
