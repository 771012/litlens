// 启动配置：后端 /api/config 告诉前端当前运行形态。
//
// 单机模式（SINGLE_USER_MODE=1）下没有登录概念，路由守卫要放行，
// 登录页也要跳走；这些判断都依赖启动时先拿到这份配置。

let cached = null

export async function loadAppConfig() {
  if (cached) return cached
  try {
    const res = await fetch('/api/config', { headers: { Accept: 'application/json' } })
    cached = await res.json()
  } catch (e) {
    // 拿不到就按完整 SaaS 模式处理，行为与改造前一致
    console.warn('读取 /api/config 失败，按 SaaS 模式处理', e)
    cached = { single_user: false, payment_enabled: false }
  }
  return cached
}

export function appConfig() {
  return cached || { single_user: false, payment_enabled: false }
}

export function isSingleUser() {
  return !!appConfig().single_user
}
