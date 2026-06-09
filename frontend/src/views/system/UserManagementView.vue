<script setup lang="ts">
import { Plus } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { computed, onMounted, reactive, ref } from 'vue'

import { listRoles, type RoleItem } from '../../api/roles'
import {
  createUser,
  listUsers,
  resetUserPassword,
  updateUser,
  type UserListItem,
} from '../../api/users'
import MainLayout from '../../layouts/MainLayout.vue'

const users = ref<UserListItem[]>([])
const roles = ref<RoleItem[]>([])
const loading = ref(false)
const dialogVisible = ref(false)
const editingUser = ref<UserListItem | null>(null)
const form = reactive({
  username: '',
  password: 'User@123456',
  display_name: '',
  email: '',
  department: '',
  role_codes: ['normal_user'],
})
const dialogTitle = computed(() => (editingUser.value ? '编辑用户' : '新增用户'))

async function loadUsers() {
  loading.value = true
  try {
    const [userResponse, roleResponse] = await Promise.all([listUsers(), listRoles()])
    users.value = userResponse.data
    roles.value = roleResponse.data
  } finally {
    loading.value = false
  }
}

function openCreateDialog() {
  editingUser.value = null
  form.username = ''
  form.password = 'User@123456'
  form.display_name = ''
  form.email = ''
  form.department = ''
  form.role_codes = ['normal_user']
  dialogVisible.value = true
}

function openEditDialog(row: UserListItem) {
  editingUser.value = row
  form.username = row.username
  form.password = ''
  form.display_name = row.display_name
  form.email = row.email ?? ''
  form.department = row.department ?? ''
  form.role_codes = row.roles.length ? [...row.roles] : [row.role]
  dialogVisible.value = true
}

async function handleSaveUser() {
  if (!form.display_name || !form.role_codes.length || (!editingUser.value && !form.username)) {
    ElMessage.warning('请填写用户名、显示名并至少选择一个角色')
    return
  }

  if (editingUser.value) {
    await updateUser(editingUser.value.id, {
      display_name: form.display_name,
      email: form.email || null,
      department: form.department || null,
      role_codes: form.role_codes,
    })
  } else {
    await createUser({
      username: form.username,
      password: form.password,
      display_name: form.display_name,
      email: form.email || null,
      department: form.department || null,
      role_codes: form.role_codes,
    })
  }

  dialogVisible.value = false
  await loadUsers()
}

async function handleToggleStatus(row: UserListItem) {
  const nextStatus = row.status === 'active' ? 'disabled' : 'active'
  await updateUser(row.id, { status: nextStatus })
  ElMessage.success(nextStatus === 'active' ? '用户已启用' : '用户已禁用')
  await loadUsers()
}

async function handleResetPassword(row: UserListItem) {
  const result = await ElMessageBox.prompt(`请输入 ${row.username} 的新密码`, '重置密码', {
    inputType: 'password',
    inputValue: 'User@123456',
    inputPattern: /^.{6,128}$/,
    inputErrorMessage: '密码长度需要在 6 到 128 个字符之间',
  })
  await resetUserPassword(row.id, result.value)
  ElMessage.success('密码已重置')
}

onMounted(loadUsers)
</script>

<template>
  <MainLayout>
    <section class="management-panel">
      <div class="management-header">
        <div>
          <span class="section-kicker">System</span>
          <h2>用户管理</h2>
        </div>
        <ElButton :icon="Plus" type="primary" @click="openCreateDialog">新增用户</ElButton>
      </div>

      <ElTable v-loading="loading" :data="users" border>
        <ElTableColumn label="用户名" prop="username" min-width="140" />
        <ElTableColumn label="显示名" prop="display_name" min-width="140" />
        <ElTableColumn label="邮箱" prop="email" min-width="180" />
        <ElTableColumn label="部门" prop="department" min-width="140" />
        <ElTableColumn label="状态" prop="status" width="110" />
        <ElTableColumn label="角色" min-width="220">
          <template #default="{ row }">
            <ElTag v-for="role in row.roles" :key="role" class="table-tag">{{ role }}</ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="250" fixed="right">
          <template #default="{ row }">
            <ElButton link type="primary" @click="openEditDialog(row)">编辑</ElButton>
            <ElButton link type="warning" @click="handleToggleStatus(row)">
              {{ row.status === 'active' ? '禁用' : '启用' }}
            </ElButton>
            <ElButton link type="danger" @click="handleResetPassword(row)">重置密码</ElButton>
          </template>
        </ElTableColumn>
      </ElTable>
    </section>

    <ElDialog v-model="dialogVisible" :title="dialogTitle" width="440px">
      <ElForm label-position="top">
        <ElFormItem label="用户名">
          <ElInput v-model.trim="form.username" />
        </ElFormItem>
        <ElFormItem label="显示名">
          <ElInput v-model.trim="form.display_name" />
        </ElFormItem>
        <ElFormItem label="邮箱">
          <ElInput v-model.trim="form.email" />
        </ElFormItem>
        <ElFormItem label="部门">
          <ElInput v-model.trim="form.department" />
        </ElFormItem>
        <ElFormItem v-if="!editingUser" label="初始密码">
          <ElInput v-model="form.password" show-password type="password" />
        </ElFormItem>
        <ElFormItem label="角色">
          <ElSelect v-model="form.role_codes" multiple>
            <ElOption
              v-for="role in roles"
              :key="role.code"
              :label="role.name"
              :value="role.code"
            />
          </ElSelect>
        </ElFormItem>
      </ElForm>
      <template #footer>
        <ElButton @click="dialogVisible = false">取消</ElButton>
        <ElButton type="primary" @click="handleSaveUser">保存</ElButton>
      </template>
    </ElDialog>
  </MainLayout>
</template>
