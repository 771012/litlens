import { ref, onMounted, onUnmounted } from 'vue'
import { authApi } from '../api/auth'

export function useQuota() {
  const usage = ref(null)
  const plan = ref('free')
  const limits = ref({})
  const loading = ref(false)

  const loadUsage = async () => {
    loading.value = true
    try {
      const data = await authApi.getUsage()
      usage.value = data.usage || {}
      plan.value = data.plan || 'free'
      limits.value = data.limits || {}
      return data
    } finally {
      loading.value = false
    }
  }

  const getAction = (action) => {
    if (!usage.value || !usage.value[action]) return null
    return usage.value[action]
  }

  const usedRatio = (action) => {
    const a = getAction(action)
    if (!a) return 0
    const limit = a.limit || 0
    if (limit >= 999999) return 0
    if (limit <= 0) return a.used > 0 ? 1 : 0
    return Math.min(1, (a.used || 0) / limit)
  }

  const isNear = (action) => {
    const r = usedRatio(action)
    return r >= 0.8 && r < 1
  }

  const isExhausted = (action) => {
    const a = getAction(action)
    if (!a) return false
    if ((a.limit || 0) >= 999999) return false
    return (a.used || 0) >= (a.limit || 0)
  }

  // 套餐发生变化（管理端调整、会员到期等）时刷新用量与配额上限
  const handleUserChanged = (event) => {
    const previousPlan = event?.detail?.previous?.plan ?? null
    const currentPlan = event?.detail?.current?.plan ?? null
    if (previousPlan !== currentPlan) {
      loadUsage().catch(() => {})
    }
  }

  onMounted(() => window.addEventListener('user:changed', handleUserChanged))
  onUnmounted(() => window.removeEventListener('user:changed', handleUserChanged))

  return { usage, plan, limits, loading, loadUsage, usedRatio, isNear, isExhausted }
}
