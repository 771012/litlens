import axios from 'axios'
import { authApi } from './auth'
import i18n, { getLocale } from '../i18n'
import { getLlmConfig } from '../composables/useLlmConfig'
import { isSingleUser } from '../config'

const api = axios.create({
  baseURL: '/api',
  timeout: 120000,
  headers: {
    'Content-Type': 'application/json',
  },
})

let pendingRequests = 0

// 带自身进度反馈的请求不触发全局 Loading：
// - 结构化抽取（页内有独立的进行中提示）
// - 论文上传（页内有上传结果区「正在上传并解析，可以先去别的页面」，
//   上传耗时长，全屏遮罩会把用户锁在原地）
// - 多篇对比（页内有进度条对话框，单次可达数分钟，遮罩锁人最严重）
const isNoGlobalLoading = (config) =>
  config && config.url &&
  /\/extraction\/[^/]+\/extract$|\/library\/upload$|\/comparison\/compare$/.test(config.url)

// Refresh mutex: prevent concurrent refresh requests
let refreshPromise = null

async function refreshTokenOnce() {
  if (refreshPromise) return refreshPromise
  refreshPromise = (async () => {
    try {
      await authApi.refresh()
    } finally {
      refreshPromise = null
    }
  })()
  return refreshPromise
}

api.interceptors.request.use(
  async (config) => {
    pendingRequests++
    if (!isNoGlobalLoading(config)) {
      window.dispatchEvent(new CustomEvent('api:request-start'))
    }

    // 告知后端当前语言，使后端错误消息按语言返回
    config.headers['Accept-Language'] = getLocale() === 'zh' ? 'zh-CN' : 'en'

    const isAuthRequest = config.url && (
      config.url.includes('/auth/login') ||
      config.url.includes('/auth/register') ||
      config.url.includes('/auth/refresh')
    )

    if (!isAuthRequest && authApi.isLoggedIn() && authApi.isTokenExpired()) {
      try {
        await refreshTokenOnce()
      } catch {
        authApi.logout()
        window.location.href = '/login'
        return Promise.reject(new Error(i18n.global.t('api.sessionExpired')))
      }
    }

    const token = authApi.getToken()
    if (token) {
      config.headers.Authorization = 'Bearer ' + token
    }

    // BYOK：带上用户自己配置的 LLM 连接参数（只存在浏览器本地，后端不落库）
    const llm = getLlmConfig()
    if (llm) {
      config.headers['X-LLM-Key'] = llm.apiKey
      config.headers['X-LLM-Base-URL'] = llm.baseUrl
      if (llm.model) config.headers['X-LLM-Model'] = llm.model
      if (llm.embeddingModel) config.headers['X-LLM-Embedding-Model'] = llm.embeddingModel
    }
    return config
  },
  (error) => {
    pendingRequests--
    if (pendingRequests === 0) {
      window.dispatchEvent(new CustomEvent('api:request-end'))
    }
    return Promise.reject(error)
  }
)

api.interceptors.response.use(
  (response) => {
    pendingRequests--
    if (pendingRequests === 0) {
      window.dispatchEvent(new CustomEvent('api:request-end'))
    }
    return response.data
  },
  async (error) => {
    pendingRequests--
    if (pendingRequests === 0) {
      window.dispatchEvent(new CustomEvent('api:request-end'))
    }

    let message = i18n.global.t('api.requestFailed')
    const originalRequest = error.config

    if (error.response) {
      const status = error.response.status
      const detail = error.response.data?.detail

      if (status === 401 && originalRequest && !originalRequest._retried) {
        // 单机模式没有令牌，不应把用户踢回登录页
        if (isSingleUser()) {
          return Promise.reject(new Error(detail || i18n.global.t('api.requestFailed')))
        }
        if (originalRequest.url && originalRequest.url.includes('/auth/refresh')) {
          authApi.logout()
          window.location.href = '/login'
          return Promise.reject(new Error(i18n.global.t('api.sessionExpired')))
        }

        if (originalRequest.url &&
            (originalRequest.url.includes('/auth/login') || originalRequest.url.includes('/auth/register'))) {
          message = detail || i18n.global.t('api.loginFailed')
          return Promise.reject(new Error(message))
        }

        try {
          await refreshTokenOnce()
          originalRequest._retried = true
          const token = authApi.getToken()
          if (token) {
            originalRequest.headers.Authorization = 'Bearer ' + token
          }
          return api(originalRequest)
        } catch (refreshErr) {
          authApi.logout()
          window.location.href = '/login'
          return Promise.reject(new Error(i18n.global.t('api.sessionExpired')))
        }
      }

      if (status === 429) {
        message = detail || i18n.global.t('api.tooManyRequests')
      } else if (status === 403) {
        message = detail || i18n.global.t('api.forbidden')
      } else if (status === 404) {
        message = detail || i18n.global.t('api.notFound')
      } else if (status === 400) {
        message = detail || i18n.global.t('api.badRequest')
      } else if (status >= 500) {
        message = detail || i18n.global.t('api.serverError')
      } else {
        message = detail || error.message
      }
    } else if (error.code === 'ECONNABORTED') {
      message = i18n.global.t('api.timeout')
    } else if (error.message) {
      message = error.message
    }

    console.error('API Error:', message)
    return Promise.reject(new Error(message))
  }
)

export default api
