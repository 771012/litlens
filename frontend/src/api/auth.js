import { ref } from 'vue'

import api from './index'

const TOKEN_KEY = 'auth_access_token'
const REFRESH_KEY = 'auth_refresh_token'
const USER_KEY = 'auth_user'

function readStoredUser() {
  const raw = localStorage.getItem(USER_KEY)
  if (!raw) return null
  try {
    return JSON.parse(raw)
  } catch (e) {
    return null
  }
}

// 全局响应式当前用户：登录/注册/资料变更/支付后同步，侧边栏与个人中心据此实时渲染
export const currentUser = ref(readStoredUser())

export function setCurrentUser(user) {
  currentUser.value = user || null
  if (user) {
    localStorage.setItem(USER_KEY, JSON.stringify(user))
  } else {
    localStorage.removeItem(USER_KEY)
  }
}

// 比较后端返回的用户快照与本地缓存是否一致（管理端改套餐/封禁、会员到期等场景需要感知）
function hasUserChanged(previous, next) {
  if (!previous || !next) return previous !== next
  return JSON.stringify(previous) !== JSON.stringify(next)
}

// 用户状态发生变化时通知依赖它的视图（如用量配额、套餐展示）刷新
function notifyUserChanged(previous, current) {
  window.dispatchEvent(new CustomEvent('user:changed', { detail: { previous, current } }))
}

export const authApi = {
  async register(username, email, password, verificationCode, displayName) {
    const result = await api.post('/auth/register', {
      username: username,
      email: email,
      password: password,
      verification_code: verificationCode,
      display_name: displayName || username,
    })
    this.saveAuth(result)
    return result
  },

  async sendVerificationCode(email) {
    return api.post('/auth/send-code', { email: email })
  },

  async sendForgotPasswordCode(email) {
    return api.post('/auth/forgot-password/send-code', { email: email })
  },

  async resetPassword(email, verificationCode, newPassword) {
    return api.post('/auth/forgot-password/reset', {
      email: email,
      verification_code: verificationCode,
      new_password: newPassword,
    })
  },

  async login(username, password) {
    const result = await api.post('/auth/login', {
      username: username,
      password: password,
    })
    this.saveAuth(result)
    return result
  },

  async logout() {
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(REFRESH_KEY)
    localStorage.removeItem(USER_KEY)
    setCurrentUser(null)
  },

  async refresh() {
    const refreshToken = localStorage.getItem(REFRESH_KEY)
    if (!refreshToken) {
      this.logout()
      throw new Error('No refresh token')
    }
    try {
      const result = await api.post('/auth/refresh', {
        refresh_token: refreshToken,
      })
      localStorage.setItem(TOKEN_KEY, result.access_token)
      localStorage.setItem(REFRESH_KEY, result.refresh_token)
      return result
    } catch (err) {
      this.logout()
      throw err
    }
  },

  async getProfile() {
    const result = await api.get('/auth/me')
    if (result && result.user) {
      const previous = currentUser.value
      setCurrentUser(result.user)
      if (hasUserChanged(previous, result.user)) {
        notifyUserChanged(previous, result.user)
      }
    }
    return result
  },

  async refreshUser() {
    try {
      const result = await this.getProfile()
      return result ? result.user : null
    } catch (e) {
      return null
    }
  },

  async updateProfile(data) {
    const result = await api.put('/auth/me', data)
    if (result.user) {
      setCurrentUser(result.user)
    }
    return result
  },

  async changePassword(oldPassword, newPassword) {
    return await api.post('/auth/change-password', {
      old_password: oldPassword,
      new_password: newPassword,
    })
  },
  async deleteAccount(password) {
    return await api.post('/auth/delete-account', { password })
  },

  async getUsage() {
    return await api.get('/auth/usage')
  },

  async upgradeRequest(plan) {
    return await api.post('/auth/upgrade-request', { plan })
  },

  async getUpgradeRequest() {
    return await api.get('/auth/upgrade-request')
  },

  saveAuth(data) {
    localStorage.setItem(TOKEN_KEY, data.access_token)
    localStorage.setItem(REFRESH_KEY, data.refresh_token)
    if (data.user) {
      setCurrentUser(data.user)
    }
  },

  getToken() {
    return localStorage.getItem(TOKEN_KEY)
  },

  getUser() {
    return currentUser.value
  },

  isLoggedIn() {
    return !!localStorage.getItem(TOKEN_KEY)
  },

  isTokenExpired(bufferSeconds = 300) {
    const token = localStorage.getItem(TOKEN_KEY)
    if (!token) return true
    try {
      const payload = JSON.parse(atob(token.split('.')[1]))
      if (!payload.exp) return true
      return Date.now() >= (payload.exp - bufferSeconds) * 1000
    } catch {
      return true
    }
  },

  isRefreshTokenExpired() {
    const token = localStorage.getItem(REFRESH_KEY)
    if (!token) return true
    try {
      const payload = JSON.parse(atob(token.split('.')[1]))
      if (!payload.exp) return true
      return Date.now() >= payload.exp * 1000
    } catch {
      return true
    }
  },

  async ensureValidToken() {
    if (!this.isLoggedIn()) return false
    if (!this.isTokenExpired()) return true
    if (this.isRefreshTokenExpired()) {
      this.logout()
      return false
    }
    await this.refresh()
    return true
  },
}

// 用户状态轮询同步：管理端改套餐/封禁、会员到期等变更发生在本会话之外，
// 需要在不刷新页面的前提下被感知，因此定时 + 回到前台/恢复网络时重新拉取用户信息
const USER_SYNC_INTERVAL_MS = 30000

let userSyncTimer = null
let userSyncListenersBound = false

async function syncCurrentUser() {
  if (!authApi.isLoggedIn()) return null
  try {
    const result = await authApi.getProfile()
    return result ? result.user : null
  } catch (e) {
    // 网络或鉴权异常时保留现有状态，统一由请求拦截器处理
    return null
  }
}

function handleVisibilityChange() {
  if (document.visibilityState === 'visible') {
    syncCurrentUser()
  }
}

export function startUserStateSync() {
  if (userSyncTimer) return
  userSyncTimer = setInterval(() => {
    if (document.visibilityState === 'visible') {
      syncCurrentUser()
    }
  }, USER_SYNC_INTERVAL_MS)
  if (!userSyncListenersBound) {
    window.addEventListener('focus', syncCurrentUser)
    window.addEventListener('online', syncCurrentUser)
    document.addEventListener('visibilitychange', handleVisibilityChange)
    userSyncListenersBound = true
  }
}

export function stopUserStateSync() {
  if (userSyncTimer) {
    clearInterval(userSyncTimer)
    userSyncTimer = null
  }
  if (userSyncListenersBound) {
    window.removeEventListener('focus', syncCurrentUser)
    window.removeEventListener('online', syncCurrentUser)
    document.removeEventListener('visibilitychange', handleVisibilityChange)
    userSyncListenersBound = false
  }
}
