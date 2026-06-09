<script setup lang="ts">
import { Search } from '@element-plus/icons-vue'
import { storeToRefs } from 'pinia'
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useAuthStore } from '../stores/auth'
import { useSystemStore } from '../stores/system'

const authStore = useAuthStore()
const systemStore = useSystemStore()
const router = useRouter()
const route = useRoute()

const { userInitials } = storeToRefs(authStore)
const navItems = computed(() =>
  [
    { label: 'Dashboard', to: '/', permission: 'dashboard:view' },
    { label: '知识问答 Agent', to: '/chat', permission: 'chat:use' },
    { label: '知识库中心', to: '/knowledge', permission: 'knowledge:view' },
    { label: 'Agent 应用', to: '/agents', permission: 'agents:run' },
    { label: 'AIOps 诊断', to: '/aiops', permission: 'aiops:use' },
    { label: 'Incident 中心', to: '/incidents', permission: 'incidents:view' },
    { label: 'MCP 工具', to: '/tools', permission: 'tools:manage' },
    { label: 'Context 调试', to: '/system/context-memory', permission: 'chat:use' },
    { label: '系统健康', to: '/system/health', permission: 'system:view' },
    { label: '审计日志', to: '/system/audit', permission: 'audit:view' },
    { label: '系统配置', to: '/system/config', permission: 'system:view' },
    { label: '用户管理', to: '/system/users', permission: 'users:manage' },
    { label: '角色权限', to: '/system/roles', permission: 'roles:manage' },
    { label: '任务中心', to: '/tasks', permission: 'tasks:view' },
  ].filter((item) => authStore.hasPermission(item.permission)),
)
const pageTitle = computed(() => (route.meta.title as string | undefined) ?? '智能业务运营工作台')

async function handleLogout() {
  await authStore.logout()
  router.push({ name: 'login' })
}

function openDiagnosis() {
  router.push({ name: 'aiops' })
}
</script>

<template>
  <div class="app-shell">
    <aside class="sidebar">
      <div class="brand">
        <span class="brand-mark">S</span>
        <div>
          <strong>SuperBiz</strong>
          <small>AI Platform</small>
        </div>
      </div>

      <nav class="nav-list" aria-label="主导航">
        <RouterLink
          v-for="item in navItems"
          :key="item.label"
          class="nav-item"
          :to="item.to"
        >
          {{ item.label }}
        </RouterLink>
      </nav>

      <div class="sidebar-status">
        <span class="pulse" :class="systemStore.status"></span>
        <div>
          <strong>私有化环境</strong>
          <small>后端服务{{ systemStore.statusText }}</small>
        </div>
      </div>
    </aside>

    <main class="workspace">
      <header class="topbar">
        <div>
          <p class="eyebrow">Enterprise AI Operations</p>
          <h1>{{ pageTitle }}</h1>
        </div>
        <div class="topbar-actions">
          <ElButton :icon="Search" aria-label="搜索" circle />
          <ElButton type="primary" @click="openDiagnosis">新建诊断</ElButton>
          <ElButton @click="handleLogout">退出</ElButton>
          <div class="avatar" :aria-label="authStore.user?.display_name">{{ userInitials }}</div>
        </div>
      </header>

      <slot />
    </main>
  </div>
</template>
