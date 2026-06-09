<script setup lang="ts">
import { Refresh } from '@element-plus/icons-vue'
import { onMounted, ref } from 'vue'

import {
  getBackupStatus,
  getDeploymentCheck,
  getSystemHealth,
  type BackupStatusReport,
  type DeploymentCheckReport,
  type SystemHealth,
} from '../../api/system'
import MainLayout from '../../layouts/MainLayout.vue'

const health = ref<SystemHealth | null>(null)
const deployment = ref<DeploymentCheckReport | null>(null)
const backup = ref<BackupStatusReport | null>(null)
const loading = ref(false)
const activeTab = ref('health')

async function loadAll() {
  loading.value = true
  try {
    const [healthResponse, deploymentResponse, backupResponse] = await Promise.all([
      getSystemHealth(),
      getDeploymentCheck(),
      getBackupStatus(),
    ])
    health.value = healthResponse.data
    deployment.value = deploymentResponse.data
    backup.value = backupResponse.data
  } finally {
    loading.value = false
  }
}

function statusType(status: string) {
  if (status === 'ok') {
    return 'success'
  }
  if (status === 'danger') {
    return 'danger'
  }
  return 'warning'
}

function formatJson(value: unknown) {
  return JSON.stringify(value ?? {}, null, 2)
}

function formatDate(value: string | null | undefined) {
  return value ? new Date(value).toLocaleString() : '-'
}

function formatBytes(value: number | null | undefined) {
  if (!value) return '-'
  if (value < 1024) return `${value} B`
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`
  return `${(value / 1024 / 1024).toFixed(1)} MB`
}

onMounted(loadAll)
</script>

<template>
  <MainLayout>
    <section v-loading="loading" class="management-panel">
      <div class="management-header">
        <div>
          <span class="section-kicker">Operations</span>
          <h2>系统运维检查</h2>
        </div>
        <div class="header-actions">
          <ElTag :type="statusType(health?.status ?? 'warn')">{{ health?.status ?? 'unknown' }}</ElTag>
          <ElButton :icon="Refresh" @click="loadAll">刷新</ElButton>
        </div>
      </div>

      <ElTabs v-model="activeTab">
        <ElTabPane label="健康检查" name="health">
          <div class="health-component-grid">
            <article v-for="item in health?.components ?? []" :key="item.name" class="health-component">
              <div>
                <span class="dot" :class="item.status"></span>
                <strong>{{ item.name }}</strong>
              </div>
              <ElTag :type="statusType(item.status)">{{ item.status }}</ElTag>
              <p>{{ item.message }}</p>
              <small>{{ item.latency_ms ?? '-' }} ms</small>
              <pre v-if="Object.keys(item.detail).length">{{ formatJson(item.detail) }}</pre>
            </article>
          </div>
        </ElTabPane>

        <ElTabPane label="部署检查" name="deployment">
          <div class="ops-summary-row">
            <div>
              <span>整体状态</span>
              <strong>{{ deployment?.status ?? '-' }}</strong>
            </div>
            <div>
              <span>检查时间</span>
              <strong>{{ formatDate(deployment?.checked_at) }}</strong>
            </div>
          </div>
          <ElTable :data="deployment?.items ?? []" border>
            <ElTableColumn label="状态" width="100">
              <template #default="{ row }">
                <ElTag :type="statusType(row.status)">{{ row.status }}</ElTag>
              </template>
            </ElTableColumn>
            <ElTableColumn label="检查项" prop="name" width="210" />
            <ElTableColumn label="结果" prop="message" min-width="260" show-overflow-tooltip />
            <ElTableColumn label="修复建议" prop="remediation" min-width="260" show-overflow-tooltip />
            <ElTableColumn type="expand">
              <template #default="{ row }">
                <pre class="json-preview">{{ formatJson(row.detail) }}</pre>
              </template>
            </ElTableColumn>
          </ElTable>
        </ElTabPane>

        <ElTabPane label="备份状态" name="backup">
          <div class="ops-summary-row">
            <div>
              <span>备份目录</span>
              <strong>{{ backup?.backup_dir ?? '-' }}</strong>
            </div>
            <div>
              <span>状态</span>
              <strong>{{ backup?.status ?? '-' }}</strong>
            </div>
            <div>
              <span>PostgreSQL</span>
              <strong>{{ backup?.postgres_latest?.name ?? '未发现' }}</strong>
            </div>
            <div>
              <span>Storage</span>
              <strong>{{ backup?.storage_latest?.name ?? '未发现' }}</strong>
            </div>
          </div>

          <ElAlert
            v-for="warning in backup?.warnings ?? []"
            :key="warning"
            :closable="false"
            :title="warning"
            class="ops-alert"
            type="warning"
          />

          <ElTable
            :data="[
              { type: 'PostgreSQL', artifact: backup?.postgres_latest },
              { type: 'Storage', artifact: backup?.storage_latest },
            ]"
            border
          >
            <ElTableColumn label="类型" prop="type" width="160" />
            <ElTableColumn label="文件">
              <template #default="{ row }">{{ row.artifact?.name ?? '-' }}</template>
            </ElTableColumn>
            <ElTableColumn label="大小" width="140">
              <template #default="{ row }">{{ formatBytes(row.artifact?.size_bytes) }}</template>
            </ElTableColumn>
            <ElTableColumn label="更新时间" width="190">
              <template #default="{ row }">{{ formatDate(row.artifact?.modified_at) }}</template>
            </ElTableColumn>
          </ElTable>

          <div class="ops-command-list">
            <div v-for="(command, name) in backup?.commands ?? {}" :key="name">
              <span>{{ name }}</span>
              <pre class="json-preview">{{ command }}</pre>
            </div>
          </div>
        </ElTabPane>

        <ElTabPane label="Metrics" name="metrics">
          <div class="ops-summary-row">
            <div>
              <span>Prometheus scrape</span>
              <strong>/metrics</strong>
            </div>
            <div>
              <span>API endpoint</span>
              <strong>/api/system/metrics</strong>
            </div>
          </div>
          <pre class="json-preview">scrape_configs:
  - job_name: "superbiz-api"
    metrics_path: /metrics
    static_configs:
      - targets: ["127.0.0.1:9900"]</pre>
        </ElTabPane>
      </ElTabs>
    </section>
  </MainLayout>
</template>
