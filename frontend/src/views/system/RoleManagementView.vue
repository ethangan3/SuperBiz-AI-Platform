<script setup lang="ts">
import { Edit, Plus } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { computed, onMounted, reactive, ref } from 'vue'

import {
  createRole,
  listPermissions,
  listRoles,
  updateRole,
  type PermissionItem,
  type RoleItem,
} from '../../api/roles'
import MainLayout from '../../layouts/MainLayout.vue'

const roles = ref<RoleItem[]>([])
const permissions = ref<PermissionItem[]>([])
const loading = ref(false)
const dialogVisible = ref(false)
const editingRole = ref<RoleItem | null>(null)
const form = reactive({
  code: '',
  name: '',
  description: '',
  permission_codes: [] as string[],
})
const dialogTitle = computed(() => (editingRole.value ? '编辑角色' : '新增角色'))
const permissionGroups = computed(() => {
  const groups = new Map<string, PermissionItem[]>()

  for (const permission of permissions.value) {
    const modulePermissions = groups.get(permission.module) ?? []
    modulePermissions.push(permission)
    groups.set(permission.module, modulePermissions)
  }

  return Array.from(groups, ([module, items]) => ({ module, items }))
})

async function loadData() {
  loading.value = true
  try {
    const [roleResponse, permissionResponse] = await Promise.all([listRoles(), listPermissions()])
    roles.value = roleResponse.data
    permissions.value = permissionResponse.data
  } finally {
    loading.value = false
  }
}

function resetForm() {
  form.code = ''
  form.name = ''
  form.description = ''
  form.permission_codes = []
}

function openCreateDialog() {
  editingRole.value = null
  resetForm()
  dialogVisible.value = true
}

function openEditDialog(row: RoleItem) {
  editingRole.value = row
  form.code = row.code
  form.name = row.name
  form.description = row.description ?? ''
  form.permission_codes = [...row.permissions]
  dialogVisible.value = true
}

async function handleSaveRole() {
  if (!form.code || !form.name) {
    ElMessage.warning('请填写角色编码和角色名称')
    return
  }

  const payload = {
    name: form.name,
    description: form.description || null,
    permission_codes: form.permission_codes,
  }

  if (editingRole.value) {
    await updateRole(editingRole.value.id, payload)
    ElMessage.success('角色已更新')
  } else {
    await createRole({
      code: form.code,
      ...payload,
    })
    ElMessage.success('角色已创建')
  }

  dialogVisible.value = false
  await loadData()
}

onMounted(loadData)
</script>

<template>
  <MainLayout>
    <section class="management-panel">
      <div class="management-header">
        <div>
          <span class="section-kicker">System</span>
          <h2>角色权限</h2>
        </div>
        <ElButton :icon="Plus" type="primary" @click="openCreateDialog">新增角色</ElButton>
      </div>

      <ElTable v-loading="loading" :data="roles" border>
        <ElTableColumn label="角色编码" prop="code" min-width="150" />
        <ElTableColumn label="角色名称" prop="name" min-width="150" />
        <ElTableColumn label="描述" prop="description" min-width="220" />
        <ElTableColumn label="权限" min-width="360">
          <template #default="{ row }">
            <ElTag
              v-for="permission in row.permissions"
              :key="permission"
              class="table-tag"
              type="success"
            >
              {{ permission }}
            </ElTag>
            <ElText v-if="!row.permissions.length" size="small" type="info">未配置</ElText>
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="110" fixed="right">
          <template #default="{ row }">
            <ElButton :icon="Edit" link type="primary" @click="openEditDialog(row)">编辑</ElButton>
          </template>
        </ElTableColumn>
      </ElTable>
    </section>

    <section class="management-panel secondary">
      <div class="management-header">
        <div>
          <span class="section-kicker">Permissions</span>
          <h2>权限清单</h2>
        </div>
      </div>
      <div class="permission-grid">
        <div v-for="permission in permissions" :key="permission.code" class="permission-item">
          <strong>{{ permission.code }}</strong>
          <span>{{ permission.name }}</span>
          <small>{{ permission.module }}</small>
        </div>
      </div>
    </section>

    <ElDialog v-model="dialogVisible" :title="dialogTitle" width="520px">
      <ElForm label-position="top">
        <ElFormItem label="角色编码">
          <ElInput
            v-model.trim="form.code"
            :disabled="Boolean(editingRole)"
            placeholder="例如 knowledge_admin"
          />
        </ElFormItem>
        <ElFormItem label="角色名称">
          <ElInput v-model.trim="form.name" placeholder="例如 知识库管理员" />
        </ElFormItem>
        <ElFormItem label="描述">
          <ElInput
            v-model.trim="form.description"
            :rows="3"
            placeholder="描述这个角色的职责边界"
            type="textarea"
          />
        </ElFormItem>
        <ElFormItem label="权限">
          <ElSelect
            v-model="form.permission_codes"
            class="role-permission-select"
            collapse-tags
            collapse-tags-tooltip
            filterable
            multiple
            placeholder="选择权限"
          >
            <ElOptionGroup
              v-for="group in permissionGroups"
              :key="group.module"
              :label="group.module"
            >
              <ElOption
                v-for="permission in group.items"
                :key="permission.code"
                :label="`${permission.name} / ${permission.code}`"
                :value="permission.code"
              />
            </ElOptionGroup>
          </ElSelect>
        </ElFormItem>
      </ElForm>
      <template #footer>
        <ElButton @click="dialogVisible = false">取消</ElButton>
        <ElButton type="primary" @click="handleSaveRole">保存</ElButton>
      </template>
    </ElDialog>
  </MainLayout>
</template>
