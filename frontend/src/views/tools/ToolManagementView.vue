<script setup lang="ts">
import { Connection, Refresh, Switch, Tools } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { computed, onMounted, reactive, ref } from 'vue'

import {
  createMCPServer,
  healthCheckMCPServer,
  listMCPServers,
  listMCPTools,
  listToolCallLogsPage,
  syncMCPServerToolsAsync,
  testCallTool,
  updateMCPServer,
  type MCPServerItem,
  type ToolCallLogItem,
  type ToolCallResult,
  type ToolItem,
} from '../../api/mcp'
import MainLayout from '../../layouts/MainLayout.vue'

const servers = ref<MCPServerItem[]>([])
const tools = ref<ToolItem[]>([])
const logs = ref<ToolCallLogItem[]>([])
const selectedServerId = ref('')
const selectedTool = ref<ToolItem | null>(null)
const loading = ref(false)
const saving = ref(false)
const syncingId = ref('')
const testing = ref(false)
const testDialogVisible = ref(false)
const testArguments = ref('{\n  "service_name": "payment-api",\n  "time_range": { "start": "now-1h", "end": "now" }\n}')
const testResult = ref<ToolCallResult | null>(null)
const selectedPreset = ref('local-aiops')
const schemaArgumentValues = reactive<Record<string, unknown>>({})
const logPagination = reactive({
  page: 1,
  page_size: 20,
  total: 0,
})

const serverPresets = [
  {
    label: '本地 AIOps',
    value: 'local-aiops',
    form: {
      name: 'local-aiops-mcp',
      address: 'python',
      transport: 'stdio',
      description: '内置本地 AIOps MCP Server',
      connection_config: '{\n  "args": ["-m", "backend.app.mcp_servers.aiops"],\n  "cwd": "."\n}',
    },
  },
  {
    label: 'Prometheus',
    value: 'prometheus',
    form: {
      name: 'prometheus-mcp',
      address: 'python',
      transport: 'stdio',
      description: '真实 Prometheus 指标 MCP Server',
      connection_config:
        '{\n  "args": ["-m", "backend.app.mcp_servers.prometheus"],\n  "cwd": ".",\n  "env": {\n    "SUPERBIZ_PROMETHEUS_URL": "http://localhost:9090",\n    "SUPERBIZ_PROMETHEUS_TOKEN": "",\n    "SUPERBIZ_OBSERVABILITY_DEFAULT_CLUSTER": "local",\n    "SUPERBIZ_OBSERVABILITY_DEFAULT_NAMESPACE": "default"\n  }\n}',
    },
  },
  {
    label: 'Loki',
    value: 'loki',
    form: {
      name: 'loki-mcp',
      address: 'python',
      transport: 'stdio',
      description: '真实 Loki 日志 MCP Server',
      connection_config:
        '{\n  "args": ["-m", "backend.app.mcp_servers.loki"],\n  "cwd": ".",\n  "env": {\n    "SUPERBIZ_LOKI_URL": "http://localhost:3100",\n    "SUPERBIZ_LOKI_TOKEN": "",\n    "SUPERBIZ_OBSERVABILITY_DEFAULT_CLUSTER": "local",\n    "SUPERBIZ_OBSERVABILITY_DEFAULT_NAMESPACE": "default"\n  }\n}',
    },
  },
  {
    label: 'Alertmanager',
    value: 'alertmanager',
    form: {
      name: 'alertmanager-mcp',
      address: 'python',
      transport: 'stdio',
      description: '真实 Alertmanager 告警 MCP Server',
      connection_config:
        '{\n  "args": ["-m", "backend.app.mcp_servers.alertmanager"],\n  "cwd": ".",\n  "env": {\n    "SUPERBIZ_ALERTMANAGER_URL": "http://localhost:9093",\n    "SUPERBIZ_ALERTMANAGER_TOKEN": "",\n    "SUPERBIZ_OBSERVABILITY_DEFAULT_CLUSTER": "local",\n    "SUPERBIZ_OBSERVABILITY_DEFAULT_NAMESPACE": "default"\n  }\n}',
    },
  },
]

const serverForm = reactive({
  name: 'local-aiops-mcp',
  address: 'python',
  transport: 'stdio',
  description: '内置本地 AIOps MCP Server',
  connection_config: '{\n  "args": ["-m", "backend.app.mcp_servers.aiops"],\n  "cwd": "."\n}',
})

const visibleTools = computed(() => {
  if (!selectedServerId.value) {
    return tools.value
  }
  return tools.value.filter((item) => item.server_id === selectedServerId.value)
})

async function loadAll() {
  loading.value = true
  try {
    const [serverResponse, toolResponse, logResponse] = await Promise.all([
      listMCPServers(),
      listMCPTools(),
      listToolCallLogsPage({ page: logPagination.page, page_size: logPagination.page_size }),
    ])
    servers.value = serverResponse.data
    tools.value = toolResponse.data
    logs.value = logResponse.data.items
    logPagination.page = logResponse.data.meta.page
    logPagination.page_size = logResponse.data.meta.page_size
    logPagination.total = logResponse.data.meta.total
    if (!selectedServerId.value && servers.value.length) {
      selectedServerId.value = servers.value[0].id
    }
  } finally {
    loading.value = false
  }
}

async function refreshToolLogs() {
  const response = await listToolCallLogsPage({ page: logPagination.page, page_size: logPagination.page_size })
  logs.value = response.data.items
  logPagination.page = response.data.meta.page
  logPagination.page_size = response.data.meta.page_size
  logPagination.total = response.data.meta.total
}

function handleLogPageChange(page: number) {
  logPagination.page = page
  void refreshToolLogs()
}

function handleLogPageSizeChange(pageSize: number) {
  logPagination.page = 1
  logPagination.page_size = pageSize
  void refreshToolLogs()
}

async function saveServer() {
  saving.value = true
  try {
    const payload = {
      name: serverForm.name,
      address: serverForm.address,
      transport: serverForm.transport,
      description: serverForm.description,
      connection_config: parseJson(serverForm.connection_config),
    }
    const existing = servers.value.find((item) => item.name === serverForm.name)
    if (existing) {
      await updateMCPServer(existing.id, payload)
      ElMessage.success('MCP Server 已更新')
    } else {
      await createMCPServer(payload)
      ElMessage.success('MCP Server 已创建')
    }
    await loadAll()
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '保存失败')
  } finally {
    saving.value = false
  }
}

function applyServerPreset(value: string) {
  const preset = serverPresets.find((item) => item.value === value)
  if (!preset) {
    return
  }
  Object.assign(serverForm, preset.form)
}

async function checkServer(server: MCPServerItem) {
  const response = await healthCheckMCPServer(server.id)
  ElMessage.success(`连接状态：${response.data.status}，工具 ${response.data.tool_count} 个`)
  await loadAll()
}

async function syncTools(server: MCPServerItem) {
  syncingId.value = server.id
  try {
    const response = await syncMCPServerToolsAsync(server.id)
    ElMessage.success(response.data.message)
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '同步任务提交失败')
  } finally {
    syncingId.value = ''
  }
}

function openTestDialog(tool: ToolItem) {
  selectedTool.value = tool
  testResult.value = null
  const defaults = defaultArgumentsForTool(tool.name)
  testArguments.value = JSON.stringify(defaults, null, 2)
  resetSchemaArguments(defaults)
  testDialogVisible.value = true
}

async function runToolTest() {
  if (!selectedTool.value) {
    return
  }
  testing.value = true
  try {
    const argumentsPayload = schemaProperties.value.length ? buildSchemaArguments() : parseJson(testArguments.value)
    const response = await testCallTool(selectedTool.value.id, argumentsPayload)
    testResult.value = response.data
    ElMessage.success('工具调用成功')
    logPagination.page = 1
    await refreshToolLogs()
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '工具调用失败')
  } finally {
    testing.value = false
  }
}

function parseJson(value: string) {
  try {
    return JSON.parse(value) as Record<string, unknown>
  } catch {
    throw new Error('JSON 格式不正确')
  }
}

function statusType(status: string) {
  if (status === 'online' || status === 'enabled' || status === 'success') {
    return 'success'
  }
  if (status === 'offline' || status === 'failed') {
    return 'danger'
  }
  if (status === 'unknown') {
    return 'warning'
  }
  return 'info'
}

function formatJson(value: unknown) {
  return JSON.stringify(value ?? {}, null, 2)
}

const schemaProperties = computed(() => {
  const schema = selectedTool.value?.schema
  if (!schema || typeof schema !== 'object') {
    return []
  }
  const typedSchema = schema as Record<string, unknown>
  const properties = typedSchema.properties
  if (!properties || typeof properties !== 'object') {
    return []
  }
  const required = Array.isArray(typedSchema.required) ? typedSchema.required.map(String) : []
  return Object.entries(properties as Record<string, Record<string, unknown>>).map(([key, property]) => ({
    key,
    label: String(property.title || key),
    description: String(property.description || ''),
    type: schemaType(property.type),
    required: required.includes(key),
  }))
})

function schemaType(value: unknown) {
  if (Array.isArray(value)) {
    return String(value.find((item) => item !== 'null') || 'string')
  }
  return String(value || 'string')
}

function defaultArgumentsForTool(toolName: string): Record<string, unknown> {
  if (toolName === 'query_metrics' || toolName === 'query_range_metrics') {
    return {
      cluster: 'local',
      namespace: 'default',
      service_name: 'payment-api',
      metric_name: 'cpu_usage',
      time_range: { start: 'now-1h', end: 'now' },
    }
  }
  if (toolName === 'query_logs' || toolName === 'query_error_logs') {
    return {
      cluster: 'local',
      namespace: 'default',
      service_name: 'payment-api',
      level: toolName === 'query_error_logs' ? 'ERROR' : undefined,
      limit: 20,
      time_range: { start: 'now-1h', end: 'now' },
    }
  }
  if (toolName === 'query_trace_related_logs') {
    return {
      cluster: 'local',
      namespace: 'default',
      trace_id: 'pay-9132',
      service_name: 'payment-api',
      limit: 20,
      time_range: { start: 'now-1h', end: 'now' },
    }
  }
  if (toolName === 'query_silences') {
    return { filter_text: '' }
  }
  return {
    cluster: 'local',
    namespace: 'default',
    service_name: 'payment-api',
    alert_name: 'CPUHigh',
    time_range: { start: 'now-1h', end: 'now' },
  }
}

function resetSchemaArguments(defaults: Record<string, unknown>) {
  Object.keys(schemaArgumentValues).forEach((key) => {
    delete schemaArgumentValues[key]
  })
  for (const property of schemaProperties.value) {
    const value = defaults[property.key]
    if (property.type === 'object') {
      schemaArgumentValues[property.key] = JSON.stringify(value ?? {}, null, 2)
    } else if (property.type === 'number' || property.type === 'integer') {
      schemaArgumentValues[property.key] = typeof value === 'number' ? value : undefined
    } else if (property.type === 'boolean') {
      schemaArgumentValues[property.key] = typeof value === 'boolean' ? value : false
    } else {
      schemaArgumentValues[property.key] = value === undefined || value === null ? '' : String(value)
    }
  }
}

function buildSchemaArguments() {
  const payload: Record<string, unknown> = {}
  for (const property of schemaProperties.value) {
    const value = schemaArgumentValues[property.key]
    if ((value === '' || value === undefined || value === null) && !property.required) {
      continue
    }
    if (property.type === 'object') {
      payload[property.key] = typeof value === 'string' ? parseJson(value) : value
    } else {
      payload[property.key] = value
    }
  }
  return payload
}

function structuredResult() {
  const structured = testResult.value?.result.structured_content
  if (structured && typeof structured === 'object') {
    return structured as Record<string, unknown>
  }
  return null
}

function formatDate(value: string | null) {
  return value ? new Date(value).toLocaleString() : '-'
}

onMounted(loadAll)
</script>

<template>
  <MainLayout>
    <section v-loading="loading" class="tool-management-grid">
      <section class="management-panel">
        <div class="management-header">
          <div>
            <span class="section-kicker">MCP</span>
            <h2>工具接入</h2>
          </div>
          <ElButton :icon="Refresh" @click="loadAll" />
        </div>

        <ElForm label-position="top">
          <ElFormItem label="快速模板">
            <ElSelect v-model="selectedPreset" @change="applyServerPreset">
              <ElOption v-for="preset in serverPresets" :key="preset.value" :label="preset.label" :value="preset.value" />
            </ElSelect>
          </ElFormItem>
          <div class="server-form-grid">
            <ElFormItem label="名称">
              <ElInput v-model.trim="serverForm.name" />
            </ElFormItem>
            <ElFormItem label="Transport">
              <ElSelect v-model="serverForm.transport">
                <ElOption label="stdio" value="stdio" />
                <ElOption label="streamable_http" value="streamable_http" />
              </ElSelect>
            </ElFormItem>
            <ElFormItem label="地址 / 命令">
              <ElInput v-model.trim="serverForm.address" />
            </ElFormItem>
          </div>
          <ElFormItem label="描述">
            <ElInput v-model.trim="serverForm.description" />
          </ElFormItem>
          <ElFormItem label="连接配置 JSON">
            <ElInput v-model="serverForm.connection_config" :rows="5" type="textarea" />
          </ElFormItem>
          <ElButton :loading="saving" type="primary" @click="saveServer">保存 MCP Server</ElButton>
        </ElForm>

        <ElDivider />

        <ElTable :data="servers" border>
          <ElTableColumn label="状态" width="100">
            <template #default="{ row }">
              <ElTag :type="statusType(row.status)">{{ row.status }}</ElTag>
            </template>
          </ElTableColumn>
          <ElTableColumn label="名称" prop="name" min-width="160" show-overflow-tooltip />
          <ElTableColumn label="Transport" prop="transport" width="140" />
          <ElTableColumn label="地址" prop="address" min-width="180" show-overflow-tooltip />
          <ElTableColumn label="最近连接" width="180">
            <template #default="{ row }">{{ formatDate(row.last_connected_at) }}</template>
          </ElTableColumn>
          <ElTableColumn label="操作" width="220" fixed="right">
            <template #default="{ row }">
              <ElButton :icon="Connection" size="small" @click="checkServer(row)">检查</ElButton>
              <ElButton
                :icon="Switch"
                :loading="syncingId === row.id"
                size="small"
                type="primary"
                @click="syncTools(row)"
              >
                异步同步
              </ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </section>

      <section class="management-panel">
        <div class="management-header">
          <div>
            <span class="section-kicker">Tools</span>
            <h2>工具目录</h2>
          </div>
          <ElSelect v-model="selectedServerId" clearable placeholder="全部 Server">
            <ElOption v-for="server in servers" :key="server.id" :label="server.name" :value="server.id" />
          </ElSelect>
        </div>

        <ElTable :data="visibleTools" border>
          <ElTableColumn label="状态" width="100">
            <template #default="{ row }">
              <ElTag :type="statusType(row.status)">{{ row.status }}</ElTag>
            </template>
          </ElTableColumn>
          <ElTableColumn label="工具名" prop="name" min-width="150" show-overflow-tooltip />
          <ElTableColumn label="Server" prop="server_name" min-width="150" show-overflow-tooltip />
          <ElTableColumn label="描述" prop="description" min-width="260" show-overflow-tooltip />
          <ElTableColumn type="expand">
            <template #default="{ row }">
              <pre class="json-preview">{{ formatJson(row.schema) }}</pre>
            </template>
          </ElTableColumn>
          <ElTableColumn label="操作" width="110" fixed="right">
            <template #default="{ row }">
              <ElButton :icon="Tools" size="small" type="primary" @click="openTestDialog(row)">测试</ElButton>
            </template>
          </ElTableColumn>
        </ElTable>
      </section>

      <section class="management-panel tool-log-panel">
        <div class="management-header">
          <div>
            <span class="section-kicker">Logs</span>
            <h2>调用日志</h2>
          </div>
        </div>
        <ElTable :data="logs" border>
          <ElTableColumn label="状态" width="100">
            <template #default="{ row }">
              <ElTag :type="statusType(row.status)">{{ row.status }}</ElTag>
            </template>
          </ElTableColumn>
          <ElTableColumn label="工具" prop="tool_name" min-width="150" />
          <ElTableColumn label="Server" prop="server_name" min-width="150" />
          <ElTableColumn label="耗时" width="110">
            <template #default="{ row }">{{ row.duration_ms ?? '-' }} ms</template>
          </ElTableColumn>
          <ElTableColumn label="错误" prop="error_message" min-width="220" show-overflow-tooltip />
          <ElTableColumn label="时间" width="180">
            <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
          </ElTableColumn>
        </ElTable>
        <ElPagination
          v-model:current-page="logPagination.page"
          v-model:page-size="logPagination.page_size"
          class="table-pagination"
          layout="total, sizes, prev, pager, next"
          :page-sizes="[10, 20, 50, 100]"
          :total="logPagination.total"
          @current-change="handleLogPageChange"
          @size-change="handleLogPageSizeChange"
        />
      </section>
    </section>

    <ElDialog v-model="testDialogVisible" width="760px" title="工具测试">
      <div class="tool-test-dialog">
        <ElAlert v-if="selectedTool" :closable="false" type="info">
          <template #title>{{ selectedTool.name }} · {{ selectedTool.server_name }}</template>
        </ElAlert>

        <ElForm v-if="schemaProperties.length" label-position="top" class="schema-test-form">
          <ElFormItem
            v-for="property in schemaProperties"
            :key="property.key"
            :label="property.label"
            :required="property.required"
          >
            <ElSwitch v-if="property.type === 'boolean'" v-model="schemaArgumentValues[property.key]" />
            <ElInputNumber
              v-else-if="property.type === 'number' || property.type === 'integer'"
              v-model="schemaArgumentValues[property.key]"
              controls-position="right"
            />
            <ElInput
              v-else-if="property.type === 'object'"
              v-model="schemaArgumentValues[property.key]"
              :rows="4"
              type="textarea"
            />
            <ElInput v-else v-model="schemaArgumentValues[property.key]" />
            <small v-if="property.description">{{ property.description }}</small>
          </ElFormItem>
        </ElForm>
        <ElInput v-else v-model="testArguments" :rows="8" type="textarea" />
        <ElButton :loading="testing" type="primary" @click="runToolTest">调用工具</ElButton>
        <ElDescriptions v-if="structuredResult()" :column="2" border size="small">
          <ElDescriptionsItem label="Source">{{ structuredResult()?.source }}</ElDescriptionsItem>
          <ElDescriptionsItem label="Severity">{{ structuredResult()?.severity }}</ElDescriptionsItem>
          <ElDescriptionsItem label="Timestamp">{{ structuredResult()?.timestamp }}</ElDescriptionsItem>
          <ElDescriptionsItem label="Summary">{{ structuredResult()?.summary }}</ElDescriptionsItem>
        </ElDescriptions>
        <pre v-if="testResult" class="json-preview">{{ formatJson(testResult.result) }}</pre>
      </div>
    </ElDialog>
  </MainLayout>
</template>
