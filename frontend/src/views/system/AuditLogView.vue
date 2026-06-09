<script setup lang="ts">
import { Download, Refresh } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { onMounted, reactive, ref } from 'vue'

import { exportAuditLogs, listAuditLogsPage, type AuditLogItem } from '../../api/system'
import MainLayout from '../../layouts/MainLayout.vue'

const logs = ref<AuditLogItem[]>([])
const loading = ref(false)
const exporting = ref(false)
const dateRange = ref<[Date, Date] | null>(null)
const filters = reactive({
  action: '',
  resource_type: '',
  risk_level: '',
})
const pagination = reactive({
  page: 1,
  page_size: 20,
  total: 0,
})

function buildParams() {
  return {
    action: filters.action || undefined,
    resource_type: filters.resource_type || undefined,
    risk_level: filters.risk_level || undefined,
    created_from: dateRange.value?.[0]?.toISOString(),
    created_to: dateRange.value?.[1]?.toISOString(),
    limit: 200,
  }
}

async function loadLogs() {
  loading.value = true
  try {
    const response = await listAuditLogsPage({
      ...buildParams(),
      page: pagination.page,
      page_size: pagination.page_size,
    })
    logs.value = response.data.items
    pagination.page = response.data.meta.page
    pagination.page_size = response.data.meta.page_size
    pagination.total = response.data.meta.total
  } finally {
    loading.value = false
  }
}

function resetAndLoadLogs() {
  pagination.page = 1
  void loadLogs()
}

function handlePageChange(page: number) {
  pagination.page = page
  void loadLogs()
}

function handlePageSizeChange(pageSize: number) {
  pagination.page = 1
  pagination.page_size = pageSize
  void loadLogs()
}

async function downloadAudit(format: 'csv' | 'json') {
  exporting.value = true
  try {
    const blob = await exportAuditLogs({ ...buildParams(), format, limit: 5000 })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `audit_logs.${format}`
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
    ElMessage.success('审计日志已导出')
  } finally {
    exporting.value = false
  }
}

function formatDate(value: string | null) {
  return value ? new Date(value).toLocaleString() : '-'
}

function formatJson(value: unknown) {
  return JSON.stringify(value ?? {}, null, 2)
}

function riskType(risk: string) {
  if (risk === 'high') return 'danger'
  if (risk === 'medium') return 'warning'
  return 'info'
}

onMounted(loadLogs)
</script>

<template>
  <MainLayout>
    <section class="management-panel">
      <div class="management-header">
        <div>
          <span class="section-kicker">Audit</span>
          <h2>审计日志</h2>
        </div>
        <div class="header-actions">
          <ElButton :icon="Refresh" :loading="loading" @click="loadLogs">刷新</ElButton>
          <ElButton :icon="Download" :loading="exporting" @click="downloadAudit('csv')">CSV</ElButton>
          <ElButton :icon="Download" :loading="exporting" @click="downloadAudit('json')">JSON</ElButton>
        </div>
      </div>

      <div class="audit-filter-bar">
        <ElInput v-model.trim="filters.action" clearable placeholder="动作，例如 knowledge.create" />
        <ElSelect v-model="filters.resource_type" clearable placeholder="资源类型">
          <ElOption label="knowledge_base" value="knowledge_base" />
          <ElOption label="document" value="document" />
          <ElOption label="agent" value="agent" />
          <ElOption label="mcp_server" value="mcp_server" />
          <ElOption label="aiops_diagnosis" value="aiops_diagnosis" />
          <ElOption label="user" value="user" />
          <ElOption label="role" value="role" />
        </ElSelect>
        <ElSelect v-model="filters.risk_level" clearable placeholder="风险等级">
          <ElOption label="high" value="high" />
          <ElOption label="medium" value="medium" />
          <ElOption label="low" value="low" />
        </ElSelect>
        <ElDatePicker
          v-model="dateRange"
          end-placeholder="结束时间"
          range-separator="至"
          start-placeholder="开始时间"
          type="datetimerange"
        />
        <ElButton type="primary" @click="resetAndLoadLogs">应用筛选</ElButton>
      </div>

      <ElTable v-loading="loading" :data="logs" border>
        <ElTableColumn label="风险" width="100">
          <template #default="{ row }">
            <ElTag :type="riskType(row.risk_level)">{{ row.risk_level }}</ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn label="动作" prop="action" min-width="180" show-overflow-tooltip />
        <ElTableColumn label="资源" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">{{ row.resource_type }} / {{ row.resource_id ?? '-' }}</template>
        </ElTableColumn>
        <ElTableColumn label="用户" min-width="150">
          <template #default="{ row }">{{ row.username ?? row.user_id ?? '-' }}</template>
        </ElTableColumn>
        <ElTableColumn label="IP" prop="ip_address" width="150" />
        <ElTableColumn label="时间" width="180">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </ElTableColumn>
        <ElTableColumn type="expand">
          <template #default="{ row }">
            <pre class="json-preview">{{ formatJson(row.detail) }}</pre>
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
  </MainLayout>
</template>
