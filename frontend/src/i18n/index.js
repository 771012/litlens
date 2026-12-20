import { createI18n } from 'vue-i18n'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import en from 'element-plus/es/locale/lang/en'
import zh from './zh'
import enMessages from './en'

const STORAGE_KEY = 'locale'
const SUPPORTED = ['zh', 'en']

function detectLocale() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (SUPPORTED.includes(saved)) return saved
  } catch (e) {
    /* ignore */
  }
  const nav = (navigator.language || 'zh-CN').toLowerCase()
  return nav.startsWith('zh') ? 'zh' : 'en'
}

const i18n = createI18n({
  legacy: false,
  locale: detectLocale(),
  fallbackLocale: 'zh',
  messages: { zh, en: enMessages },
})

// Element Plus 语言包映射（供 el-config-provider 动态切换）
export const elementLocales = { zh: zhCn, en }

export function getLocale() {
  return i18n.global.locale.value
}

export function setLocale(locale) {
  if (!SUPPORTED.includes(locale)) return
  i18n.global.locale.value = locale
  try {
    localStorage.setItem(STORAGE_KEY, locale)
  } catch (e) {
    /* ignore */
  }
  document.documentElement.lang = locale === 'zh' ? 'zh-CN' : 'en'
}

// 供模板/脚本内联调用 t（composition 模式下在 setup 外用）
export function t(key, ...args) {
  return i18n.global.t(key, ...args)
}

export default i18n