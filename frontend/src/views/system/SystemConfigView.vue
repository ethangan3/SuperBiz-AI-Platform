<script setup lang="ts">
import { Refresh } from '@element-plus/icons-vue'
import { onMounted, ref } from 'vue'

import { getSystemConfig, type SystemConfigItem } from '../../api/system'
import MainLayout from '../../layouts/MainLayout.vue'

const items = ref<SystemConfigItem[]>([])
const loading = ref(false)

async function loadConfig() {
  loading.value = true
  try {
    const response = await getSystemConfig()
    items.value = response.data
  } finally {
    loading.value = false
  }
}

function formatValue(value: SystemConfigItem['value']) {
  if (Array.isArray(value)) {
    return value.join(', ')
  }
  return value ?? '-'
}

onMounted(loadConfig)
</script>

<template>
  <MainLayout>
    <section class="management-panel">
      <div class="management-header">
        <div>
          <span class="section-kicker">Config</span>
          <h2>系统配置</h2>
        </div>
        <ElButton :icon="Refresh" :loading="loading" @click="loadConfig">刷新</ElButton>
      </div>

      <ElTable v-loading="loading" :data="items" border>
        <ElTableColumn label="配置项" prop="key" min-width="220" />
        <ElTableColumn label="当前值" min-width="320" show-overflow-tooltip>
          <template #default="{ row }">
            <ElText :type="row.secret ? 'warning' : undefined">{{ formatValue(row.value) }}</ElText>
          </template>
        </ElTableColumn>
        <ElTableColumn label="说明" prop="description" min-width="260" />
      </ElTable>
    </section>
  </MainLayout>
</template>
