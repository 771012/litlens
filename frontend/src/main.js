import { createApp } from 'vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import * as ElementPlusIconsVue from '@element-plus/icons-vue'
import App from './App.vue'
import router from './router'
import i18n from './i18n'
import { loadAppConfig } from './config'

const app = createApp(App)
app.use(ElementPlus, { size: 'default', zIndex: 3000 })
app.use(i18n)

// 注册所有图标（按需方式: 后续可仅注册使用到的图标）
for (const [key, component] of Object.entries(ElementPlusIconsVue)) {
  app.component(key, component)
}

// 全局错误处理
app.config.errorHandler = (err, vm, info) => {
  console.error('Vue 全局错误:', err, info)
}

// 关键顺序：app.use(router) 会**立刻发起首次导航**，如果此时启动配置
// （单机 / SaaS）还没就绪，路由守卫会按 SaaS 分支把未登录用户弹去 /login。
// 因此必须先等 loadAppConfig 完成，再装路由、再挂载。
loadAppConfig().finally(() => {
  app.use(router)
  app.mount('#app')
})
