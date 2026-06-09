<script setup lang="ts">
import { Delete, Edit, Plus, View } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import {
  createKnowledgeBase,
  deleteKnowledgeBase,
  listKnowledgeBases,
  updateKnowledgeBase,
  type KnowledgeBaseItem,
} from '../../api/knowledge'
import MainLayout from '../../layouts/MainLayout.vue'
import { useAuthStore } from '../../stores/auth'

const router = useRouter()
const authStore = useAuthStore()
const knowledgeBases = ref<KnowledgeBaseItem[]>([])
const loading = ref(false)
const dialogVisible = ref(false)
const editingKnowledgeBase = ref<KnowledgeBaseItem | null>(null)
const form = reactive({
  name: '',
  description: '',
  visibility: 'private',
})
const dialogTitle = computed(() => (editingKnowledgeBase.value ? '编辑知识库' : '新建知识库'))
const canManageKnowledge = computed(() => authStore.hasPermission('knowledge:manage'))

async function loadKnowledgeBases() {
  loading.value = true
  try {
    const response = await listKnowledgeBases()
    knowledgeBases.value = response.data
  } finally {
    loading.value = false
  }
}

function resetForm() {
  form.name = ''
  form.description = ''
  form.visibility = 'private'
}

function openCreateDialog() {
  editingKnowledgeBase.value = null
  resetForm()
  dialogVisible.value = true
}

function openEditDialog(row: KnowledgeBaseItem) {
  editingKnowledgeBase.value = row
  form.name = row.name
  form.description = row.description ?? ''
  form.visibility = row.visibility
  dialogVisible.value = true
}

async function handleSave() {
  if (!form.name) {
    ElMessage.warning('请填写知识库名称')
    return
  }

  const payload = {
    name: form.name,
    description: form.description || null,
    visibility: form.visibility,
  }

  if (editingKnowledgeBase.value) {
    await updateKnowledgeBase(editingKnowledgeBase.value.id, payload)
    ElMessage.success('知识库已更新')
  } else {
    await createKnowledgeBase(payload)
    ElMessage.success('知识库已创建')
  }

  dialogVisible.value = false
  await loadKnowledgeBases()
}

async function handleDelete(row: KnowledgeBaseItem) {
  await ElMessageBox.confirm(`确认删除知识库「${row.name}」？`, '删除知识库', {
    confirmButtonText: '删除',
    cancelButtonText: '取消',
    type: 'warning',
  })
  await deleteKnowledgeBase(row.id)
  ElMessage.success('知识库已删除')
  await loadKnowledgeBases()
}

function openDetail(row: KnowledgeBaseItem) {
  router.push({ name: 'knowledge-detail', params: { id: row.id } })
}

function formatDate(value: string) {
  return new Date(value).toLocaleString()
}

function visibilityLabel(value: string) {
  const labels: Record<string, string> = {
    private: '私有',
    team: '团队',
    public: '公开',
  }
  return labels[value] ?? value
}

onMounted(loadKnowledgeBases)
</script>

<template>
  <MainLayout>
    <section class="management-panel">
      <div class="management-header">
        <div>
          <span class="section-kicker">Knowledge</span>
          <h2>知识库中心</h2>
        </div>
        <ElButton
          v-if="canManageKnowledge"
          :icon="Plus"
          type="primary"
          @click="openCreateDialog"
        >
          新建知识库
        </ElButton>
      </div>

      <ElTable v-loading="loading" :data="knowledgeBases" border>
        <ElTableColumn label="名称" min-width="180">
          <template #default="{ row }">
            <ElButton link type="primary" @click="openDetail(row)">{{ row.name }}</ElButton>
          </template>
        </ElTableColumn>
        <ElTableColumn label="描述" prop="description" min-width="260" />
        <ElTableColumn label="可见性" width="110">
          <template #default="{ row }">
            <ElTag>{{ visibilityLabel(row.visibility) }}</ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn label="文档数" prop="document_count" width="100" />
        <ElTableColumn label="更新时间" min-width="180">
          <template #default="{ row }">{{ formatDate(row.updated_at) }}</template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="230" fixed="right">
          <template #default="{ row }">
            <ElButton :icon="View" link type="primary" @click="openDetail(row)">详情</ElButton>
            <ElButton
              v-if="row.can_edit"
              :icon="Edit"
              link
              type="primary"
              @click="openEditDialog(row)"
            >
              编辑
            </ElButton>
            <ElButton
              v-if="row.can_manage_permissions"
              :icon="Delete"
              link
              type="danger"
              @click="handleDelete(row)"
            >
              删除
            </ElButton>
          </template>
        </ElTableColumn>
      </ElTable>
    </section>

    <ElDialog v-model="dialogVisible" :title="dialogTitle" width="480px">
      <ElForm label-position="top">
        <ElFormItem label="名称">
          <ElInput v-model.trim="form.name" placeholder="例如 运维知识库" />
        </ElFormItem>
        <ElFormItem label="描述">
          <ElInput
            v-model.trim="form.description"
            :rows="3"
            placeholder="描述这个知识库覆盖的业务范围"
            type="textarea"
          />
        </ElFormItem>
        <ElFormItem label="可见性">
          <ElSegmented
            v-model="form.visibility"
            :options="[
              { label: '私有', value: 'private' },
              { label: '团队', value: 'team' },
              { label: '公开', value: 'public' },
            ]"
          />
        </ElFormItem>
      </ElForm>
      <template #footer>
        <ElButton @click="dialogVisible = false">取消</ElButton>
        <ElButton type="primary" @click="handleSave">保存</ElButton>
      </template>
    </ElDialog>
  </MainLayout>
</template>
