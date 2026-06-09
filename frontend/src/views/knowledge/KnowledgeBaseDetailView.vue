<script setup lang="ts">
import { ArrowLeft, Check, Delete, Refresh, Search, UploadFilled } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { listRoles, type RoleItem } from '../../api/roles'
import { listUsers, type UserListItem } from '../../api/users'
import {
  activateDocumentVersion,
  createEvalCase,
  createEvalSet,
  deleteDocument,
  getEvalRun,
  getKnowledgeBase,
  getRetrievalConfig,
  listDocumentVersions,
  listDocumentsPage,
  listEvalCases,
  listEvalSets,
  listKnowledgeBasePermissions,
  reindexDocument,
  retrievalTest,
  runEvalSet,
  updateKnowledgeBasePermissions,
  updateRetrievalConfig,
  uploadDocumentVersion,
  uploadDocumentsBatch,
  type DocumentBatchUploadItem,
  type DocumentItem,
  type KnowledgeBaseItem,
  type KnowledgeBasePermissionInput,
  type KnowledgeBasePermissionItem,
  type RagEvalCaseItem,
  type RagEvalRunItem,
  type RagEvalSetItem,
  type RetrievalConfigItem,
  type RetrievalResultItem,
} from '../../api/knowledge'
import MainLayout from '../../layouts/MainLayout.vue'

const route = useRoute()
const router = useRouter()
const knowledgeBaseId = computed(() => String(route.params.id ?? ''))
const knowledgeBase = ref<KnowledgeBaseItem | null>(null)
const documents = ref<DocumentItem[]>([])
const permissions = ref<KnowledgeBasePermissionItem[]>([])
const permissionRows = ref<KnowledgeBasePermissionInput[]>([])
const users = ref<UserListItem[]>([])
const roles = ref<RoleItem[]>([])
const retrievalResults = ref<RetrievalResultItem[]>([])
const evalSets = ref<RagEvalSetItem[]>([])
const evalCases = ref<RagEvalCaseItem[]>([])
const selectedEvalSetId = ref('')
const lastEvalRun = ref<RagEvalRunItem | null>(null)
const batchResults = ref<DocumentBatchUploadItem[]>([])
const versionDocuments = ref<DocumentItem[]>([])
const versionDialogVisible = ref(false)
const versionTarget = ref<DocumentItem | null>(null)
const loading = ref(false)
const uploading = ref(false)
const savingPermissions = ref(false)
const savingConfig = ref(false)
const searching = ref(false)
const evaluating = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)
const folderInput = ref<HTMLInputElement | null>(null)
const versionFileInput = ref<HTMLInputElement | null>(null)
const documentPagination = reactive({
  page: 1,
  page_size: 20,
  total: 0,
})
const activeRunStatuses = new Set(['pending', 'queued', 'running'])
let evalRefreshTimer: number | undefined

const canEditKnowledge = computed(() => Boolean(knowledgeBase.value?.can_edit))
const canManageKnowledgePermissions = computed(() => Boolean(knowledgeBase.value?.can_manage_permissions))
const acceptedExtensions = '.txt,.md,.markdown,.pdf,.docx,.html,.htm,.csv'

const retrievalForm = reactive({
  query: '',
  topK: 5,
})

const retrievalConfigForm = reactive<RetrievalConfigItem>({
  top_k: 5,
  chunk_size: 800,
  chunk_overlap: 100,
  reranker_enabled: true,
  reranker_provider: 'local',
  embedding_provider: 'local',
  embedding_model: 'local-hashing',
})

const evalSetForm = reactive({
  name: '',
  description: '',
})

const evalCaseForm = reactive({
  question: '',
  expected_answer: '',
  expected_sources: '',
  should_answer: true,
  tags: '',
})

async function loadDetail() {
  loading.value = true
  try {
    const [knowledgeBaseResponse, documentResponse, retrievalConfigResponse, evalSetResponse] = await Promise.all([
      getKnowledgeBase(knowledgeBaseId.value),
      listDocumentsPage(knowledgeBaseId.value, {
        page: documentPagination.page,
        page_size: documentPagination.page_size,
      }),
      getRetrievalConfig(knowledgeBaseId.value),
      listEvalSets(knowledgeBaseId.value),
    ])
    knowledgeBase.value = knowledgeBaseResponse.data
    documents.value = documentResponse.data.items
    documentPagination.page = documentResponse.data.meta.page
    documentPagination.page_size = documentResponse.data.meta.page_size
    documentPagination.total = documentResponse.data.meta.total
    evalSets.value = evalSetResponse.data
    applyRetrievalConfig(retrievalConfigResponse.data)
    retrievalForm.topK = retrievalConfigResponse.data.top_k
    if (knowledgeBaseResponse.data.can_manage_permissions) {
      await loadPermissionContext()
    } else {
      permissions.value = []
      permissionRows.value = []
    }
    if (selectedEvalSetId.value) {
      await loadEvalCases()
    }
  } finally {
    loading.value = false
  }
}

function handleDocumentPageChange(page: number) {
  documentPagination.page = page
  void loadDetail()
}

function handleDocumentPageSizeChange(pageSize: number) {
  documentPagination.page = 1
  documentPagination.page_size = pageSize
  void loadDetail()
}

async function loadPermissionContext() {
  const permissionResponse = await listKnowledgeBasePermissions(knowledgeBaseId.value)
  const [userResponse, roleResponse] = await Promise.allSettled([listUsers(), listRoles()])
  permissions.value = permissionResponse.data
  permissionRows.value = permissionResponse.data.map((item) => ({
    subject_type: item.subject_type,
    subject_id: item.subject_id,
    access_level: item.access_level,
  }))
  users.value = userResponse.status === 'fulfilled' ? userResponse.value.data : []
  roles.value = roleResponse.status === 'fulfilled' ? roleResponse.value.data : []
}

function applyRetrievalConfig(config: RetrievalConfigItem) {
  Object.assign(retrievalConfigForm, config)
}

function openFilePicker() {
  fileInput.value?.click()
}

function openFolderPicker() {
  folderInput.value?.click()
}

function requireKnowledgeEdit() {
  if (canEditKnowledge.value) {
    return true
  }
  ElMessage.warning('没有编辑该知识库的权限')
  return false
}

function requirePermissionManagement() {
  if (canManageKnowledgePermissions.value) {
    return true
  }
  ElMessage.warning('没有管理该知识库权限的权限')
  return false
}

async function handleBatchFiles(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (!files.length) {
    return
  }
  if (!requireKnowledgeEdit()) {
    return
  }
  uploading.value = true
  try {
    const response = await uploadDocumentsBatch(knowledgeBaseId.value, files)
    batchResults.value = response.data.items
    const failedCount = batchResults.value.filter((item) => item.error).length
    if (failedCount) {
      ElMessage.warning(`已提交 ${files.length - failedCount} 个文件，${failedCount} 个失败`)
    } else {
      ElMessage.success(`已提交 ${files.length} 个索引任务`)
    }
    await loadDetail()
  } finally {
    uploading.value = false
  }
}

async function handleRetrievalTest() {
  if (!retrievalForm.query) {
    ElMessage.warning('请输入检索内容')
    return
  }
  searching.value = true
  try {
    const response = await retrievalTest(knowledgeBaseId.value, retrievalForm.query, retrievalForm.topK)
    retrievalResults.value = response.data
  } finally {
    searching.value = false
  }
}

async function handleDeleteDocument(row: DocumentItem) {
  if (!requireKnowledgeEdit()) {
    return
  }
  await ElMessageBox.confirm(`确认删除文档「${row.file_name}」v${row.version}？`, '删除文档', {
    confirmButtonText: '删除',
    cancelButtonText: '取消',
    type: 'warning',
  })
  await deleteDocument(knowledgeBaseId.value, row.id)
  ElMessage.success('文档已删除')
  await loadDetail()
}

async function handleReindexDocument(row: DocumentItem) {
  if (!requireKnowledgeEdit()) {
    return
  }
  await reindexDocument(knowledgeBaseId.value, row.id)
  ElMessage.info('重新索引任务已提交')
  await loadDetail()
}

async function showVersions(row: DocumentItem) {
  versionTarget.value = row
  const response = await listDocumentVersions(knowledgeBaseId.value, row.id)
  versionDocuments.value = response.data
  versionDialogVisible.value = true
}

function openVersionUpload(row: DocumentItem) {
  if (!requireKnowledgeEdit()) {
    return
  }
  versionTarget.value = row
  versionFileInput.value?.click()
}

async function handleVersionFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || !versionTarget.value) {
    return
  }
  if (!requireKnowledgeEdit()) {
    return
  }
  uploading.value = true
  try {
    await uploadDocumentVersion(knowledgeBaseId.value, versionTarget.value.id, file)
    ElMessage.info('新版本已上传，索引任务正在后台执行')
    await showVersions(versionTarget.value)
    await loadDetail()
  } finally {
    uploading.value = false
  }
}

async function handleActivateVersion(row: DocumentItem) {
  if (!requireKnowledgeEdit()) {
    return
  }
  await activateDocumentVersion(knowledgeBaseId.value, row.id)
  ElMessage.success('版本已激活')
  await showVersions(row)
  await loadDetail()
}

function addPermissionRow() {
  permissionRows.value.push({ subject_type: 'user', subject_id: '', access_level: 'viewer' })
}

function removePermissionRow(index: number) {
  permissionRows.value.splice(index, 1)
}

async function savePermissions() {
  if (!requirePermissionManagement()) {
    return
  }
  if (!permissionRows.value.some((item) => item.access_level === 'owner')) {
    ElMessage.warning('至少保留一个 owner')
    return
  }
  savingPermissions.value = true
  try {
    const response = await updateKnowledgeBasePermissions(knowledgeBaseId.value, permissionRows.value)
    permissions.value = response.data
    ElMessage.success('权限已保存')
  } finally {
    savingPermissions.value = false
  }
}

async function saveRetrievalConfig() {
  if (!requireKnowledgeEdit()) {
    return
  }
  savingConfig.value = true
  try {
    const response = await updateRetrievalConfig(knowledgeBaseId.value, retrievalConfigForm)
    applyRetrievalConfig(response.data)
    ElMessage.success('检索配置已保存')
  } finally {
    savingConfig.value = false
  }
}

async function createNewEvalSet() {
  if (!requireKnowledgeEdit()) {
    return
  }
  if (!evalSetForm.name.trim()) {
    ElMessage.warning('请输入评测集名称')
    return
  }
  const response = await createEvalSet(knowledgeBaseId.value, {
    name: evalSetForm.name.trim(),
    description: evalSetForm.description || null,
  })
  evalSetForm.name = ''
  evalSetForm.description = ''
  selectedEvalSetId.value = response.data.id
  await loadEvalSets()
  await loadEvalCases()
}

async function loadEvalSets() {
  const response = await listEvalSets(knowledgeBaseId.value)
  evalSets.value = response.data
}

async function loadEvalCases() {
  if (!selectedEvalSetId.value) {
    evalCases.value = []
    return
  }
  const response = await listEvalCases(knowledgeBaseId.value, selectedEvalSetId.value)
  evalCases.value = response.data
}

async function createNewEvalCase() {
  if (!requireKnowledgeEdit()) {
    return
  }
  if (!selectedEvalSetId.value || !evalCaseForm.question.trim()) {
    ElMessage.warning('请选择评测集并填写问题')
    return
  }
  await createEvalCase(knowledgeBaseId.value, selectedEvalSetId.value, {
    question: evalCaseForm.question.trim(),
    expected_answer: evalCaseForm.expected_answer || null,
    expected_sources: splitCsv(evalCaseForm.expected_sources),
    should_answer: evalCaseForm.should_answer,
    tags: splitCsv(evalCaseForm.tags),
  })
  evalCaseForm.question = ''
  evalCaseForm.expected_answer = ''
  evalCaseForm.expected_sources = ''
  evalCaseForm.should_answer = true
  evalCaseForm.tags = ''
  await loadEvalCases()
  await loadEvalSets()
}

async function runSelectedEvalSet() {
  if (!requireKnowledgeEdit()) {
    return
  }
  if (!selectedEvalSetId.value) {
    ElMessage.warning('请选择评测集')
    return
  }
  evaluating.value = true
  try {
    const response = await runEvalSet(knowledgeBaseId.value, selectedEvalSetId.value, retrievalConfigForm.top_k)
    lastEvalRun.value = response.data
    ElMessage.info('RAG 评测任务已提交')
  } finally {
    evaluating.value = false
  }
}

async function refreshEvalRun() {
  if (!lastEvalRun.value) {
    return
  }
  const response = await getEvalRun(knowledgeBaseId.value, lastEvalRun.value.id)
  lastEvalRun.value = response.data
}

async function autoRefreshEvalRun() {
  if (lastEvalRun.value && activeRunStatuses.has(lastEvalRun.value.status)) {
    try {
      await refreshEvalRun()
    } catch {
      // Keep background polling quiet; manual refresh still reports errors through the request layer.
    }
  }
}

function goBack() {
  router.push({ name: 'knowledge' })
}

function formatDate(value: string | null | undefined) {
  return value ? new Date(value).toLocaleString() : '-'
}

function formatFileSize(size: number) {
  if (size < 1024) {
    return `${size} B`
  }
  if (size < 1024 * 1024) {
    return `${(size / 1024).toFixed(1)} KB`
  }
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

function statusType(status: string) {
  if (['indexed', 'success', 'parsed'].includes(status)) {
    return 'success'
  }
  if (['failed'].includes(status)) {
    return 'danger'
  }
  if (['running', 'parsing', 'queued', 'pending'].includes(status)) {
    return 'warning'
  }
  return 'info'
}

function subjectOptions(type: string) {
  if (type === 'role') {
    return roles.value.map((role) => ({ label: `${role.name} / ${role.code}`, value: role.id }))
  }
  if (type === 'department') {
    const departments = Array.from(new Set(users.value.map((user) => user.department).filter(Boolean))) as string[]
    return departments.map((department) => ({ label: department, value: department }))
  }
  return users.value.map((user) => ({ label: `${user.display_name} / ${user.username}`, value: user.id }))
}

function splitCsv(value: string) {
  return value
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)
}

function formatJson(value: unknown) {
  return JSON.stringify(value ?? {}, null, 2)
}

onMounted(async () => {
  await loadDetail()
  evalRefreshTimer = window.setInterval(autoRefreshEvalRun, 5000)
})

onUnmounted(() => {
  if (evalRefreshTimer) {
    window.clearInterval(evalRefreshTimer)
  }
})
</script>

<template>
  <MainLayout>
    <section class="management-panel">
      <div class="management-header">
        <div>
          <span class="section-kicker">Knowledge</span>
          <h2>{{ knowledgeBase?.name ?? '知识库详情' }}</h2>
        </div>
        <div class="header-actions">
          <ElButton :icon="ArrowLeft" @click="goBack">返回</ElButton>
          <ElButton :icon="Refresh" :loading="loading" @click="loadDetail">刷新</ElButton>
        </div>
      </div>

      <ElDescriptions v-if="knowledgeBase" :column="4" border>
        <ElDescriptionsItem label="可见性">{{ knowledgeBase.visibility }}</ElDescriptionsItem>
        <ElDescriptionsItem label="文档数">{{ knowledgeBase.document_count }}</ElDescriptionsItem>
        <ElDescriptionsItem label="默认 top_k">{{ knowledgeBase.top_k }}</ElDescriptionsItem>
        <ElDescriptionsItem label="更新时间">{{ formatDate(knowledgeBase.updated_at) }}</ElDescriptionsItem>
        <ElDescriptionsItem label="描述" :span="4">
          {{ knowledgeBase.description || '暂无描述' }}
        </ElDescriptionsItem>
      </ElDescriptions>
    </section>

    <section class="management-panel secondary">
      <ElTabs>
        <ElTabPane label="文档">
          <div class="management-header">
            <div>
              <span class="section-kicker">Documents</span>
              <h2>文档与版本</h2>
            </div>
            <div v-if="canEditKnowledge" class="header-actions">
              <input
                ref="fileInput"
                style="display: none"
                type="file"
                multiple
                :accept="acceptedExtensions"
                @change="handleBatchFiles"
              />
              <input
                ref="folderInput"
                style="display: none"
                type="file"
                multiple
                webkitdirectory
                @change="handleBatchFiles"
              />
              <input
                ref="versionFileInput"
                style="display: none"
                type="file"
                :accept="acceptedExtensions"
                @change="handleVersionFile"
              />
              <ElButton :icon="UploadFilled" :loading="uploading" type="primary" @click="openFilePicker">
                批量上传
              </ElButton>
              <ElButton :loading="uploading" @click="openFolderPicker">文件夹上传</ElButton>
            </div>
          </div>

          <ElTable v-loading="loading" :data="documents" border>
            <ElTableColumn label="文件名" prop="file_name" min-width="220" />
            <ElTableColumn label="版本" width="100">
              <template #default="{ row }">
                <ElTag :type="row.is_latest ? 'success' : 'info'">v{{ row.version }}</ElTag>
              </template>
            </ElTableColumn>
            <ElTableColumn label="类型" prop="file_type" width="90" />
            <ElTableColumn label="大小" width="110">
              <template #default="{ row }">{{ formatFileSize(row.file_size) }}</template>
            </ElTableColumn>
            <ElTableColumn label="解析" width="110">
              <template #default="{ row }">
                <ElTag :type="statusType(row.parse_status)">{{ row.parse_status }}</ElTag>
              </template>
            </ElTableColumn>
            <ElTableColumn label="索引" width="110">
              <template #default="{ row }">
                <ElTag :type="statusType(row.index_status)">{{ row.index_status }}</ElTag>
              </template>
            </ElTableColumn>
            <ElTableColumn label="分片" prop="chunk_count" width="80" />
            <ElTableColumn label="上传时间" min-width="170">
              <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
            </ElTableColumn>
            <ElTableColumn label="操作" width="250" fixed="right">
              <template #default="{ row }">
                <ElButton link type="primary" @click="showVersions(row)">版本</ElButton>
                <ElButton v-if="canEditKnowledge" link type="primary" @click="openVersionUpload(row)">新版本</ElButton>
                <ElButton v-if="canEditKnowledge" :icon="Refresh" link type="primary" @click="handleReindexDocument(row)">
                  重索引
                </ElButton>
                <ElButton v-if="canEditKnowledge" :icon="Delete" link type="danger" @click="handleDeleteDocument(row)">
                  删除
                </ElButton>
              </template>
            </ElTableColumn>
          </ElTable>
          <ElPagination
            v-model:current-page="documentPagination.page"
            v-model:page-size="documentPagination.page_size"
            class="table-pagination"
            layout="total, sizes, prev, pager, next"
            :page-sizes="[10, 20, 50, 100]"
            :total="documentPagination.total"
            @current-change="handleDocumentPageChange"
            @size-change="handleDocumentPageSizeChange"
          />

          <div v-if="batchResults.length" class="retrieval-results">
            <article v-for="item in batchResults" :key="item.file_name" class="retrieval-result">
              <div class="retrieval-result-meta">
                <strong>{{ item.file_name }}</strong>
                <ElTag :type="item.error ? 'danger' : 'success'">{{ item.error ? 'failed' : 'queued' }}</ElTag>
              </div>
              <p>{{ item.error || item.task?.title }}</p>
            </article>
          </div>
        </ElTabPane>

        <ElTabPane v-if="canManageKnowledgePermissions" label="权限">
          <div class="management-header">
            <div>
              <span class="section-kicker">Access</span>
              <h2>知识库权限</h2>
            </div>
            <div class="header-actions">
              <ElButton @click="addPermissionRow">添加</ElButton>
              <ElButton :loading="savingPermissions" type="primary" @click="savePermissions">保存</ElButton>
            </div>
          </div>

          <ElTable :data="permissionRows" border>
            <ElTableColumn label="主体类型" width="150">
              <template #default="{ row }">
                <ElSelect v-model="row.subject_type">
                  <ElOption label="用户" value="user" />
                  <ElOption label="角色" value="role" />
                  <ElOption label="部门" value="department" />
                </ElSelect>
              </template>
            </ElTableColumn>
            <ElTableColumn label="主体">
              <template #default="{ row }">
                <ElSelect v-model="row.subject_id" filterable>
                  <ElOption
                    v-for="option in subjectOptions(row.subject_type)"
                    :key="option.value"
                    :label="option.label"
                    :value="option.value"
                  />
                </ElSelect>
              </template>
            </ElTableColumn>
            <ElTableColumn label="级别" width="150">
              <template #default="{ row }">
                <ElSelect v-model="row.access_level">
                  <ElOption label="viewer" value="viewer" />
                  <ElOption label="editor" value="editor" />
                  <ElOption label="owner" value="owner" />
                </ElSelect>
              </template>
            </ElTableColumn>
            <ElTableColumn label="操作" width="90">
              <template #default="{ $index }">
                <ElButton link type="danger" @click="removePermissionRow($index)">移除</ElButton>
              </template>
            </ElTableColumn>
          </ElTable>
        </ElTabPane>

        <ElTabPane label="检索配置">
          <div class="management-header">
            <div>
              <span class="section-kicker">Retrieval</span>
              <h2>检索配置与测试</h2>
            </div>
            <ElButton
              v-if="canEditKnowledge"
              :loading="savingConfig"
              type="primary"
              @click="saveRetrievalConfig"
            >
              保存配置
            </ElButton>
          </div>

          <ElForm label-width="150px" class="retrieval-form">
            <ElFormItem label="top_k">
              <ElInputNumber v-model="retrievalConfigForm.top_k" :disabled="!canEditKnowledge" :max="20" :min="1" />
            </ElFormItem>
            <ElFormItem label="chunk size">
              <ElInputNumber v-model="retrievalConfigForm.chunk_size" :disabled="!canEditKnowledge" :max="8000" :min="100" />
            </ElFormItem>
            <ElFormItem label="overlap">
              <ElInputNumber v-model="retrievalConfigForm.chunk_overlap" :disabled="!canEditKnowledge" :max="2000" :min="0" />
            </ElFormItem>
            <ElFormItem label="rerank">
              <ElSwitch v-model="retrievalConfigForm.reranker_enabled" :disabled="!canEditKnowledge" />
            </ElFormItem>
            <ElFormItem label="reranker provider">
              <ElSelect v-model="retrievalConfigForm.reranker_provider" :disabled="!canEditKnowledge">
                <ElOption label="local" value="local" />
                <ElOption label="dashscope" value="dashscope" />
              </ElSelect>
            </ElFormItem>
            <ElFormItem label="embedding provider">
              <ElSelect v-model="retrievalConfigForm.embedding_provider" :disabled="!canEditKnowledge">
                <ElOption label="local" value="local" />
                <ElOption label="dashscope" value="dashscope" />
              </ElSelect>
            </ElFormItem>
            <ElFormItem label="embedding model">
              <ElInput v-model="retrievalConfigForm.embedding_model" :disabled="!canEditKnowledge" />
            </ElFormItem>
          </ElForm>

          <div class="retrieval-form">
            <ElInput v-model.trim="retrievalForm.query" :rows="3" placeholder="输入问题或关键词" type="textarea" />
            <div class="retrieval-actions">
              <ElInputNumber v-model="retrievalForm.topK" :max="20" :min="1" />
              <ElButton :icon="Search" :loading="searching" type="primary" @click="handleRetrievalTest">
                检索
              </ElButton>
            </div>
          </div>

          <div v-if="retrievalResults.length" class="retrieval-results">
            <article v-for="result in retrievalResults" :key="result.chunk_id" class="retrieval-result">
              <div class="retrieval-result-meta">
                <strong>{{ result.file_name }}</strong>
                <ElTag type="success">score {{ result.score }}</ElTag>
              </div>
              <p>{{ result.content }}</p>
            </article>
          </div>
          <ElEmpty v-else description="暂无检索结果" />
        </ElTabPane>

        <ElTabPane label="RAG 评测">
          <div class="management-header">
            <div>
              <span class="section-kicker">Evaluation</span>
              <h2>评测集</h2>
            </div>
            <div class="header-actions">
              <ElButton :icon="Refresh" @click="loadEvalSets">刷新</ElButton>
              <ElButton
                v-if="canEditKnowledge"
                :icon="Check"
                :loading="evaluating"
                type="primary"
                @click="runSelectedEvalSet"
              >
                运行评测
              </ElButton>
            </div>
          </div>

          <div v-if="canEditKnowledge" class="retrieval-form">
            <ElInput v-model.trim="evalSetForm.name" placeholder="评测集名称" />
            <ElInput v-model.trim="evalSetForm.description" placeholder="描述" />
            <ElButton type="primary" @click="createNewEvalSet">新建评测集</ElButton>
          </div>

          <ElSelect v-model="selectedEvalSetId" clearable placeholder="选择评测集" @change="loadEvalCases">
            <ElOption
              v-for="item in evalSets"
              :key="item.id"
              :label="`${item.name} (${item.case_count})`"
              :value="item.id"
            />
          </ElSelect>

          <div v-if="canEditKnowledge" class="retrieval-form">
            <ElInput v-model.trim="evalCaseForm.question" placeholder="问题" />
            <ElInput v-model.trim="evalCaseForm.expected_answer" placeholder="期望答案关键词，用逗号分隔" />
            <ElInput v-model.trim="evalCaseForm.expected_sources" placeholder="期望来源文件/文档 ID，用逗号分隔" />
            <ElSwitch v-model="evalCaseForm.should_answer" active-text="应回答" inactive-text="应拒答" />
            <ElInput v-model.trim="evalCaseForm.tags" placeholder="标签，用逗号分隔" />
            <ElButton type="primary" @click="createNewEvalCase">添加问题</ElButton>
          </div>

          <ElTable :data="evalCases" border>
            <ElTableColumn label="问题" prop="question" min-width="260" show-overflow-tooltip />
            <ElTableColumn label="应回答" width="90">
              <template #default="{ row }">
                <ElTag :type="row.should_answer ? 'success' : 'warning'">{{ row.should_answer ? 'yes' : 'no' }}</ElTag>
              </template>
            </ElTableColumn>
            <ElTableColumn label="期望来源" min-width="180">
              <template #default="{ row }">{{ row.expected_sources.join(', ') || '-' }}</template>
            </ElTableColumn>
          </ElTable>

          <section v-if="lastEvalRun" class="management-panel secondary">
            <div class="management-header">
              <div>
                <span class="section-kicker">Run {{ lastEvalRun.status }}</span>
                <h2>评测结果</h2>
              </div>
              <ElButton :icon="Refresh" @click="refreshEvalRun">刷新结果</ElButton>
            </div>
            <pre class="json-preview">{{ formatJson(lastEvalRun.metrics) }}</pre>
            <ElTable :data="lastEvalRun.results" border>
              <ElTableColumn label="问题" prop="question" min-width="240" show-overflow-tooltip />
              <ElTableColumn label="通过" width="90">
                <template #default="{ row }">
                  <ElTag :type="row.passed ? 'success' : 'danger'">{{ row.passed ? 'pass' : 'fail' }}</ElTag>
                </template>
              </ElTableColumn>
              <ElTableColumn label="指标" min-width="240">
                <template #default="{ row }">
                  <pre class="json-preview">{{ formatJson(row.metrics) }}</pre>
                </template>
              </ElTableColumn>
            </ElTable>
          </section>
        </ElTabPane>
      </ElTabs>
    </section>

    <ElDialog v-model="versionDialogVisible" width="760px" title="文档版本">
      <ElTable :data="versionDocuments" border>
        <ElTableColumn label="文件名" prop="file_name" min-width="220" />
        <ElTableColumn label="版本" width="100">
          <template #default="{ row }">
            <ElTag :type="row.is_latest ? 'success' : 'info'">v{{ row.version }}</ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn label="索引" width="110">
          <template #default="{ row }">
            <ElTag :type="statusType(row.index_status)">{{ row.index_status }}</ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn label="时间" width="180">
          <template #default="{ row }">{{ formatDate(row.created_at) }}</template>
        </ElTableColumn>
        <ElTableColumn v-if="canEditKnowledge" label="操作" width="100">
          <template #default="{ row }">
            <ElButton :disabled="row.is_latest" link type="primary" @click="handleActivateVersion(row)">
              激活
            </ElButton>
          </template>
        </ElTableColumn>
      </ElTable>
    </ElDialog>
  </MainLayout>
</template>
