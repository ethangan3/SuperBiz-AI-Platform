import { defineStore } from 'pinia'

import { getSystemHealth, type SystemHealth } from '../api/system'

export const useSystemStore = defineStore('system', {
  state: () => ({
    health: null as SystemHealth | null,
    requestId: '',
    loading: false,
    error: '',
  }),
  getters: {
    status: (state) => {
      if (state.loading) {
        return 'warn'
      }

      if (state.error) {
        return 'danger'
      }

      if (state.health?.status === 'danger') {
        return 'danger'
      }

      return state.health?.status === 'ok' ? 'ok' : 'warn'
    },
    statusText: (state) => {
      if (state.loading) {
        return '连接中'
      }

      if (state.error) {
        return '连接失败'
      }

      if (state.health?.status === 'danger') {
        return '异常'
      }

      if (state.health?.status === 'warn') {
        return '部分异常'
      }

      return '在线'
    },
    detail: (state) => state.error || state.health?.environment || 'local',
  },
  actions: {
    async loadHealth() {
      this.loading = true
      this.error = ''

      try {
        const response = await getSystemHealth()
        this.health = response.data
        this.requestId = response.request_id ?? ''
      } catch (error) {
        this.error = error instanceof Error ? error.message : '后端连接异常'
      } finally {
        this.loading = false
      }
    },
  },
})
