import { createRouter, createWebHistory } from 'vue-router'

import { useAuthStore } from '../stores/auth'
import AIOpsDiagnosisView from '../views/aiops/AIOpsDiagnosisView.vue'
import AgentCenterView from '../views/agents/AgentCenterView.vue'
import AgentChatView from '../views/chat/AgentChatView.vue'
import DashboardView from '../views/dashboard/DashboardView.vue'
import IncidentCenterView from '../views/incidents/IncidentCenterView.vue'
import KnowledgeBaseDetailView from '../views/knowledge/KnowledgeBaseDetailView.vue'
import KnowledgeBaseListView from '../views/knowledge/KnowledgeBaseListView.vue'
import LoginView from '../views/LoginView.vue'
import AuditLogView from '../views/system/AuditLogView.vue'
import ContextMemoryDebugView from '../views/system/ContextMemoryDebugView.vue'
import SystemConfigView from '../views/system/SystemConfigView.vue'
import SystemHealthView from '../views/system/SystemHealthView.vue'
import RoleManagementView from '../views/system/RoleManagementView.vue'
import UserManagementView from '../views/system/UserManagementView.vue'
import TaskCenterView from '../views/tasks/TaskCenterView.vue'
import ToolManagementView from '../views/tools/ToolManagementView.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: LoginView,
      meta: { public: true },
    },
    {
      path: '/',
      name: 'dashboard',
      component: DashboardView,
      meta: { title: '智能业务运营工作台', permission: 'dashboard:view' },
    },
    {
      path: '/knowledge',
      name: 'knowledge',
      component: KnowledgeBaseListView,
      meta: { title: '知识库中心', permission: 'knowledge:view' },
    },
    {
      path: '/chat',
      name: 'chat',
      component: AgentChatView,
      meta: { title: '知识问答 Agent', permission: 'chat:use' },
    },
    {
      path: '/agents',
      name: 'agents',
      component: AgentCenterView,
      meta: { title: 'Agent 应用中心', permission: 'agents:run' },
    },
    {
      path: '/aiops',
      name: 'aiops',
      component: AIOpsDiagnosisView,
      meta: { title: 'AIOps 智能诊断', permission: 'aiops:use' },
    },
    {
      path: '/incidents',
      name: 'incidents',
      component: IncidentCenterView,
      meta: { title: 'Incident 事件中心', permission: 'incidents:view' },
    },
    {
      path: '/tools',
      name: 'tools',
      component: ToolManagementView,
      meta: { title: 'MCP 工具管理', permission: 'tools:manage' },
    },
    {
      path: '/knowledge/:id',
      name: 'knowledge-detail',
      component: KnowledgeBaseDetailView,
      meta: { title: '知识库详情', permission: 'knowledge:view' },
    },
    {
      path: '/system/users',
      name: 'users',
      component: UserManagementView,
      meta: { title: '用户管理', permission: 'users:manage' },
    },
    {
      path: '/system/health',
      name: 'system-health',
      component: SystemHealthView,
      meta: { title: '系统健康', permission: 'system:view' },
    },
    {
      path: '/system/audit',
      name: 'audit',
      component: AuditLogView,
      meta: { title: '审计日志', permission: 'audit:view' },
    },
    {
      path: '/system/config',
      name: 'system-config',
      component: SystemConfigView,
      meta: { title: '系统配置', permission: 'system:view' },
    },
    {
      path: '/system/context-memory',
      name: 'context-memory',
      component: ContextMemoryDebugView,
      meta: { title: 'Context / Memory 调试', permission: 'chat:use' },
    },
    {
      path: '/system/roles',
      name: 'roles',
      component: RoleManagementView,
      meta: { title: '角色权限', permission: 'roles:manage' },
    },
    {
      path: '/tasks',
      name: 'tasks',
      component: TaskCenterView,
      meta: { title: '任务中心', permission: 'tasks:view' },
    },
    {
      path: '/:pathMatch(.*)*',
      redirect: '/',
    },
  ],
})

router.beforeEach(async (to) => {
  const authStore = useAuthStore()

  if (!authStore.ready) {
    await authStore.restoreSession()
  }

  if (!to.meta.public && !authStore.isAuthenticated) {
    return { name: 'login' }
  }

  const permission = to.meta.permission as string | undefined
  if (permission && !authStore.hasPermission(permission)) {
    return { name: 'dashboard' }
  }

  if (to.name === 'login' && authStore.isAuthenticated) {
    return { name: 'dashboard' }
  }

  return true
})
