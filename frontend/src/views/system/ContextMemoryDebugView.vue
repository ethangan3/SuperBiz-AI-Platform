<script setup lang="ts">
import { Delete, Refresh, SwitchButton, View } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, onMounted, reactive, ref } from 'vue'

import { previewContext, type ContextPreviewResult } from '../../api/context'
import { deleteMemory, listMemories, updateMemory, type MemoryItem } from '../../api/memory'
import MainLayout from '../../layouts/MainLayout.vue'

const memories = ref<MemoryItem[]>([])
const preview = ref<ContextPreviewResult | null>(null)
const loading = ref(false)
const previewLoading = ref(false)

const filters = reactive({
  status: 'active',
  memory_type: '',
})

const previewForm = reactive({
  session_id: '',
  query: '',
  top_k: 5,
  memory_types: [] as string[],
})

const statusRows = computed(() => {
  const counts = new Map<string, number>()
  for (const item of memories.value) {
    counts.set(item.status, (counts.get(item.status) ?? 0) + 1)
  }
  return ['active', 'pending', 'pending_conflict', 'archived'].map((status) => ({
    status,
    count: counts.get(status) ?? 0,
  }))
})

async function loadMemories() {
  loading.value = true
  try {
    const response = await listMemories({
      status: filters.status || undefined,
      memory_type: filters.memory_type || undefined,
    })
    memories.value = response.data
  } finally {
    loading.value = false
  }
}

async function runPreview() {
  if (!previewForm.session_id.trim() || !previewForm.query.trim()) {
    ElMessage.warning('需要填写 session_id 和 query')
    return
  }
  previewLoading.value = true
  try {
    const response = await previewContext({
      session_id: previewForm.session_id.trim(),
      query: previewForm.query.trim(),
      top_k: previewForm.top_k,
      memory_types: previewForm.memory_types.length ? previewForm.memory_types : null,
    })
    preview.value = response.data
  } finally {
    previewLoading.value = false
  }
}

async function setMemoryStatus(row: MemoryItem, status: string) {
  await updateMemory(row.memory_id, {
    status,
    needs_confirmation: status === 'active' ? false : row.needs_confirmation,
  })
  ElMessage.success(status === 'active' ? 'Memory 已激活' : 'Memory 已归档')
  await loadMemories()
}

async function removeMemory(row: MemoryItem) {
  await ElMessageBox.confirm('确定删除这条 memory 吗？', '删除 Memory', {
    confirmButtonText: '删除',
    cancelButtonText: '取消',
    type: 'warning',
  })
  await deleteMemory(row.memory_id)
  ElMessage.success('Memory 已删除')
  await loadMemories()
}

function statusType(status: string) {
  if (status === 'active') {
    return 'success'
  }
  if (status === 'pending_conflict') {
    return 'danger'
  }
  if (status === 'pending') {
    return 'warning'
  }
  return 'info'
}

function formatDate(value: string | null) {
  return value ? new Date(value).toLocaleString() : '-'
}

function formatJson(value: unknown) {
  return JSON.stringify(value ?? {}, null, 2)
}

onMounted(loadMemories)
</script>

<template>
  <MainLayout>
    <section class="context-debug-grid">
      <section class="management-panel">
        <div class="management-header">
          <div>
            <span class="section-kicker">Memory</span>
            <h2>记忆调试</h2>
          </div>
          <ElButton :icon="Refresh" :loading="loading" @click="loadMemories">刷新</ElButton>
        </div>

        <div class="context-debug-summary">
          <div v-for="item in statusRows" :key="item.status">
            <span>{{ item.status }}</span>
            <strong>{{ item.count }}</strong>
          </div>
        </div>

        <div class="context-debug-filters">
          <ElSelect v-model="filters.status" clearable placeholder="状态">
            <ElOption label="active" value="active" />
            <ElOption label="pending" value="pending" />
            <ElOption label="pending_conflict" value="pending_conflict" />
            <ElOption label="archived" value="archived" />
          </ElSelect>
          <ElSelect v-model="filters.memory_type" clearable placeholder="类型">
            <ElOption label="preference" value="preference" />
            <ElOption label="profile" value="profile" />
            <ElOption label="constraint" value="constraint" />
            <ElOption label="episodic" value="episodic" />
            <ElOption label="knowledge" value="knowledge" />
            <ElOption label="task_state" value="task_state" />
          </ElSelect>
          <ElButton type="primary" @click="loadMemories">应用</ElButton>
        </div>

        <ElTable v-loading="loading" :data="memories" border>
          <ElTableColumn label="状态" width="130">
            <template #default="{ row }">
              <ElTag :type="statusType(row.status)">{{ row.status }}</ElTag>
            </template>
          </ElTableColumn>
          <ElTableColumn label="类型" prop="memory_type" width="120" />
          <ElTableColumn label="内容" prop="content" min-width="260" show-overflow-tooltip />
          <ElTableColumn label="置信度" width="100">
            <template #default="{ row }">{{ Number(row.confidence).toFixed(2) }}</template>
          </ElTableColumn>
          <ElTableColumn label="命中" prop="access_count" width="80" />
          <ElTableColumn label="更新时间" min-width="170">
            <template #default="{ row }">{{ formatDate(row.updated_at) }}</template>
          </ElTableColumn>
          <ElTableColumn label="操作" width="230" fixed="right">
            <template #default="{ row }">
              <div class="table-action-row">
                <ElButton
                  v-if="row.status !== 'active'"
                  :icon="SwitchButton"
                  size="small"
                  type="success"
                  @click="setMemoryStatus(row, 'active')"
                >
                  激活
                </ElButton>
                <ElButton
                  v-if="row.status !== 'archived'"
                  :icon="View"
                  size="small"
                  @click="setMemoryStatus(row, 'archived')"
                >
                  归档
                </ElButton>
                <ElButton :icon="Delete" size="small" type="danger" plain @click="removeMemory(row)">
                  删除
                </ElButton>
              </div>
            </template>
          </ElTableColumn>
        </ElTable>
      </section>

      <section class="management-panel">
        <div class="management-header">
          <div>
            <span class="section-kicker">Context</span>
            <h2>上下文预览</h2>
          </div>
          <ElButton :loading="previewLoading" type="primary" @click="runPreview">预览</ElButton>
        </div>

        <ElForm label-position="top" class="context-preview-form">
          <ElFormItem label="Session ID">
            <ElInput v-model.trim="previewForm.session_id" placeholder="chat session id" />
          </ElFormItem>
          <ElFormItem label="Query">
            <ElInput v-model="previewForm.query" :rows="3" type="textarea" />
          </ElFormItem>
          <div class="context-preview-controls">
            <ElFormItem label="Top K">
              <ElInputNumber v-model="previewForm.top_k" :min="1" :max="20" controls-position="right" />
            </ElFormItem>
            <ElFormItem label="Memory Types">
              <ElSelect v-model="previewForm.memory_types" multiple collapse-tags clearable placeholder="自动">
                <ElOption label="preference" value="preference" />
                <ElOption label="profile" value="profile" />
                <ElOption label="constraint" value="constraint" />
                <ElOption label="episodic" value="episodic" />
                <ElOption label="knowledge" value="knowledge" />
                <ElOption label="task_state" value="task_state" />
              </ElSelect>
            </ElFormItem>
          </div>
        </ElForm>

        <ElTabs v-if="preview" class="context-preview-tabs">
          <ElTabPane label="命中记忆" name="memories">
            <ElTable :data="preview.selected_memories" border>
              <ElTableColumn label="类型" prop="memory_type" width="120" />
              <ElTableColumn label="分数" width="90">
                <template #default="{ row }">{{ Number(row.score ?? 0).toFixed(3) }}</template>
              </ElTableColumn>
              <ElTableColumn label="摘要" prop="summary" min-width="260" show-overflow-tooltip />
              <ElTableColumn label="原因" prop="match_reason" min-width="240" show-overflow-tooltip />
            </ElTable>
          </ElTabPane>
          <ElTabPane label="预算" name="budget">
            <pre class="json-preview">{{ formatJson(preview.budget_report) }}</pre>
          </ElTabPane>
          <ElTabPane label="裁剪" name="trimmed">
            <pre class="json-preview">{{ formatJson(preview.trimmed_sections) }}</pre>
          </ElTabPane>
          <ElTabPane label="Messages" name="messages">
            <pre class="json-preview">{{ formatJson(preview.messages) }}</pre>
          </ElTabPane>
        </ElTabs>
      </section>
    </section>
  </MainLayout>
</template>

<style scoped>
.context-debug-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.2fr) minmax(360px, 0.8fr);
  gap: 18px;
  align-items: start;
}

.context-debug-summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}

.context-debug-summary div {
  min-height: 72px;
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: var(--panel-soft);
}

.context-debug-summary span,
.context-debug-summary strong {
  display: block;
}

.context-debug-summary span {
  color: var(--muted);
  font-size: 12px;
  font-weight: 760;
}

.context-debug-summary strong {
  margin-top: 10px;
  font-size: 20px;
}

.context-debug-filters,
.context-preview-controls {
  display: grid;
  grid-template-columns: minmax(140px, 0.6fr) minmax(160px, 0.8fr) auto;
  gap: 10px;
  align-items: center;
  margin-bottom: 14px;
}

.context-preview-form {
  display: grid;
  gap: 4px;
}

.context-preview-tabs {
  margin-top: 12px;
}

@media (max-width: 1180px) {
  .context-debug-grid,
  .context-debug-summary,
  .context-debug-filters,
  .context-preview-controls {
    grid-template-columns: 1fr;
  }
}
</style>
