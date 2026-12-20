import { createApp } from 'vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import * as ElementPlusIconsVue from '@element-plus/icons-vue'
import Admin from './views/Admin.vue'
import i18n from './i18n'

const app = createApp(Admin)
app.use(ElementPlus, { size: 'default', zIndex: 3000 })
app.use(i18n)

for (const [key, component] of Object.entries(ElementPlusIconsVue)) {
  app.component(key, component)
}

app.config.errorHandler = (err, vm, info) => {
  console.error('Vue 全局错误:', err, info)
}

app.mount('#app')