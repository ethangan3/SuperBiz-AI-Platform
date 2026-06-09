<script setup lang="ts">
import { reactive } from 'vue'
import { useRouter } from 'vue-router'

import { useAuthStore } from '../stores/auth'
import { useSystemStore } from '../stores/system'

const authStore = useAuthStore()
const systemStore = useSystemStore()
const router = useRouter()

const form = reactive({
  username: 'admin',
  password: 'Admin@123456',
})

async function handleLogin() {
  try {
    await authStore.login(form.username, form.password)
    router.push({ name: 'dashboard' })
  } catch {
    // Error message is stored in authStore.error.
  }
}
</script>

<template>
  <section class="login-shell">
    <div class="login-panel">
      <div class="login-brand">
        <span class="brand-mark">S</span>
        <div>
          <strong>SuperBiz</strong>
          <small>AI Platform</small>
        </div>
      </div>

      <div class="login-copy">
        <span class="section-kicker">Secure Console</span>
        <h1>登录智能业务运营平台</h1>
        <p>使用默认管理员账号进入 Dashboard，后续可以继续接入 RBAC、菜单权限和审计日志。</p>
      </div>

      <ElForm class="login-form" label-position="top" @submit.prevent="handleLogin">
        <ElFormItem label="用户名">
          <ElInput v-model.trim="form.username" autocomplete="username" />
        </ElFormItem>
        <ElFormItem label="密码">
          <ElInput
            v-model="form.password"
            autocomplete="current-password"
            show-password
            type="password"
          />
        </ElFormItem>
        <p v-if="authStore.error" class="login-error">{{ authStore.error }}</p>
        <ElButton
          class="login-button"
          native-type="submit"
          type="primary"
          :loading="authStore.loading"
        >
          登录
        </ElButton>
      </ElForm>

      <div class="login-hint">
        <span>默认账号</span>
        <strong>admin / Admin@123456</strong>
      </div>
    </div>

    <aside class="login-side">
      <span class="section-kicker">MVP Login Flow</span>
      <h2>PostgreSQL 用户表、后端认证接口和前端登录态已经连通。</h2>
      <div class="login-status-list">
        <div>
          <span class="dot" :class="systemStore.status"></span>
          <strong>Backend API</strong>
          <small>{{ systemStore.statusText }}</small>
        </div>
        <div>
          <span class="dot ok"></span>
          <strong>Auth Token</strong>
          <small>HMAC signed</small>
        </div>
        <div>
          <span class="dot ok"></span>
          <strong>Database</strong>
          <small>PostgreSQL</small>
        </div>
      </div>
    </aside>
  </section>
</template>
