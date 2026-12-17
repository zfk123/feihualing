import { defineStore } from 'pinia'
import { authApi } from '@/api'
import { disconnectSocket } from '@/utils/socket'

function loadStoredUser() {
  try {
    return JSON.parse(sessionStorage.getItem('fhl_user') || 'null')
  } catch (e) {
    return null
  }
}

export const useAuthStore = defineStore('auth', {
  state: () => ({
    token: sessionStorage.getItem('fhl_token') || '',
    user: loadStoredUser(),
  }),
  getters: {
    isLoggedIn: (state) => !!state.token,
    userId: (state) => state.user?.id ?? null,
    username: (state) => state.user?.username || '',
  },
  actions: {
    setAuth(token, user) {
      this.token = token
      this.user = user
      sessionStorage.setItem('fhl_token', token)
      sessionStorage.setItem('fhl_user', JSON.stringify(user))
    },
    async login(payload) {
      const data = await authApi.login(payload)
      this.setAuth(data.token, data.user)
      return data
    },
    async register(payload) {
      return authApi.register(payload)
    },
    async fetchMe() {
      const user = await authApi.me()
      this.user = user
      sessionStorage.setItem('fhl_user', JSON.stringify(user))
      return user
    },
    updateUser(patch) {
      this.user = { ...(this.user || {}), ...patch }
      sessionStorage.setItem('fhl_user', JSON.stringify(this.user))
    },
    async logout() {
      try {
        await authApi.logout()
      } catch (e) {
        // 忽略登出接口异常，本地仍然清理
      }
      this.clear()
    },
    clear() {
      this.token = ''
      this.user = null
      sessionStorage.removeItem('fhl_token')
      sessionStorage.removeItem('fhl_user')
      disconnectSocket()
    },
  },
})
