import { defineStore } from 'pinia'

import { getMe, login, logout, type UserProfile } from '../api/auth'
import { clearTokens, getAccessToken, setTokens } from '../api/http'

export const useAuthStore = defineStore('auth', {
  state: () => ({
    user: null as UserProfile | null,
    ready: false,
    loading: false,
    error: '',
  }),
  getters: {
    isAuthenticated: (state) => Boolean(state.user),
    userInitials: (state) => {
      const name = state.user?.display_name || state.user?.username || 'AD'
      return name.slice(0, 2).toUpperCase()
    },
    hasPermission: (state) => {
      return (permission: string) => Boolean(state.user?.permissions.includes(permission))
    },
  },
  actions: {
    async restoreSession() {
      if (!getAccessToken()) {
        this.ready = true
        return
      }

      try {
        const response = await getMe()
        this.user = response.data
      } catch {
        clearTokens()
      } finally {
        this.ready = true
      }
    },

    async login(username: string, password: string) {
      this.error = ''
      this.loading = true

      try {
        const response = await login(username, password)
        setTokens(response.data.access_token, response.data.refresh_token)
        this.user = response.data.user
      } catch (error) {
        this.error = error instanceof Error ? error.message : '登录失败，请稍后重试'
        throw error
      } finally {
        this.loading = false
      }
    },

    async logout() {
      try {
        if (getAccessToken()) {
          await logout()
        }
      } finally {
        clearTokens()
        this.user = null
      }
    },
  },
})
