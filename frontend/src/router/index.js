import { createRouter, createWebHistory } from 'vue-router'
import { authApi } from '../api/auth'
import { isSingleUser, loadAppConfig } from '../config'
import i18n from '../i18n'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('../views/Login.vue'),
    meta: { title: 'router.login', guest: true },
  },
  {
    path: '/',
    redirect: '/library',
  },
  {
    path: '/library',
    name: 'Library',
    component: () => import('../views/Library.vue'),
    meta: { title: 'router.library', icon: 'FolderOpened', requiresAuth: true },
  },
  {
    path: '/extraction',
    name: 'Extraction',
    component: () => import('../views/Extraction.vue'),
    meta: { title: 'router.extraction', icon: 'Search', requiresAuth: true },
  },
  {
    path: '/comparison',
    name: 'Comparison',
    component: () => import('../views/Comparison.vue'),
    meta: { title: 'router.comparison', icon: 'DataAnalysis', requiresAuth: true },
  },
  {
    path: '/chat',
    name: 'Chat',
    component: () => import('../views/Chat.vue'),
    meta: { title: 'router.chat', icon: 'ChatDotRound', requiresAuth: true },
  },
  {
    path: '/profile',
    name: 'Profile',
    component: () => import('../views/Profile.vue'),
    meta: { title: 'router.profile', requiresAuth: true },
  },
  {
    path: '/payment',
    name: 'Payment',
    component: () => import('../views/Payment.vue'),
    meta: { title: 'router.payment', requiresAuth: true },
  },
  {
    path: '/terms',
    name: 'Terms',
    component: () => import('../views/PolicyPage.vue'),
    meta: { title: 'router.terms', policyKey: 'terms' },
  },
  {
    path: '/privacy',
    name: 'Privacy',
    component: () => import('../views/PolicyPage.vue'),
    meta: { title: 'router.privacy', policyKey: 'privacy' },
  },
  {
    path: '/disclaimer',
    name: 'Disclaimer',
    component: () => import('../views/PolicyPage.vue'),
    meta: { title: 'router.disclaimer', policyKey: 'disclaimer' },
  },
  {
    path: '/:pathMatch(.*)*',
    name: 'NotFound',
    component: () => import('../views/NotFound.vue'),
    meta: { title: 'router.notFound' },
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

// 路由守卫
router.beforeEach(async (to, from, next) => {
  // 双保险：等启动配置就绪再判断（已缓存时同步返回，无额外开销）。
  // 防止任何在 loadAppConfig 完成前发起的导航按 SaaS 分支误判。
  await loadAppConfig()

  // 单机模式：没有登录概念，全部放行；登录/注册页无意义，直接回文献库
  if (isSingleUser()) {
    // SaaS 专属页面：个人信息（套餐/用量）与支付页，单机版没有对应概念
    if (to.path === '/profile' || to.path === '/payment') {
      next('/library')
      return
    }
    if (to.meta.guest || to.path === '/login') {
      next('/library')
      return
    }
    next()
    return
  }

  const isLoggedIn = authApi.isLoggedIn()

  // 需要认证但未登录 -> 跳转登录
  if (to.meta.requiresAuth && !isLoggedIn) {
    next({ path: '/login', query: { redirect: to.fullPath } })
    return
  }

  // 已登录但 token 已过期 -> 主动刷新，避免页面加载后出现 401
  if (to.meta.requiresAuth && isLoggedIn && authApi.isTokenExpired()) {
    try {
      await authApi.ensureValidToken()
    } catch {
      authApi.logout()
      next({ path: '/login', query: { redirect: to.fullPath } })
      return
    }
  }

  // 已登录用户访问登录页 -> 跳转首页
  if (to.meta.guest && isLoggedIn) {
    next('/library')
    return
  }

  next()
})

// 按当前语言设置页面标题
router.afterEach((to) => {
  const key = to.meta.title
  document.title = key ? i18n.global.t(key) : 'AI Literature Compare'
})

export default router
