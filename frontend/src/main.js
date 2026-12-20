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
app.use(router)
app.use(i18n)

// 注册所有图标（按需方式: 后续可仅注册使用到的图标）
for (const [key, component] of Object.entries(ElementPlusIconsVue)) {
  app.component(key, component)
}

// 全局错误处理
app.config.errorHandler = (err, vm, info) => {
  console.error('Vue 全局错误:', err, info)
}

// 先拿到运行形态（单机 / SaaS）再挂载，避免路由守卫在配置就绪前执行
loadAppConfig().finally(() => {
  app.mount('#app')
})
