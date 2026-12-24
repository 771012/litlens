<template>
  <el-config-provider :locale="elementLocale">
  <!-- 右上角：语言切换 + 全局反馈按钮（反馈依赖账号体系，单机模式隐藏） -->
  <LangToggle />
  <FeedbackButton v-if="!isSingleUser()" />

  <!-- 公开独立页（登录 / 政策页） -->
  <router-view v-if="isStandalonePage" />

  <!-- 主页面 -->
  <el-container v-else style="height: 100vh">
    <el-aside width="260px" style="background: var(--ink)">
      <Sidebar />
    </el-aside>
    <el-container direction="vertical">
      <el-main style="padding: 24px 32px; background: var(--warm-bg)">
        <router-view v-slot="{ Component }">
          <transition name="page">
            <component :is="Component" />
          </transition>
        </router-view>
      </el-main>
      <SiteFooter v-if="!isSingleUser()" />
    </el-container>
  </el-container>
  </el-config-provider>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRoute } from 'vue-router'
import Sidebar from './components/Sidebar.vue'
import SiteFooter from './components/SiteFooter.vue'
import FeedbackButton from './components/FeedbackButton.vue'
import LangToggle from './components/LangToggle.vue'
import { elementLocales, getLocale } from './i18n'
import { authApi, startUserStateSync, stopUserStateSync } from './api/auth'
import { isSingleUser } from './config'

const route = useRoute()

const elementLocale = computed(() => elementLocales[getLocale()])
const isStandalonePage = computed(() => ['/login', '/terms', '/privacy', '/disclaimer'].includes(route.path))

onMounted(() => {
  if (authApi.isLoggedIn() || isSingleUser()) {
    authApi.refreshUser()
  }
  startUserStateSync()
})

onUnmounted(() => {
  stopUserStateSync()
})
</script>

<style>
/* ===== Design Tokens ===== */
:root {
  --ink: #1A1C24;
  --ink-light: #252730;
  --ink-surface: #2E3039;
  --warm-bg: #F8F7F4;
  --cream: #EEECE7;
  --sapphire: #4A6FA5;
  --sapphire-light: #5E83BD;
  --sapphire-subtle: rgba(74, 111, 165, 0.08);
  --amber: #D4915E;
  --amber-light: #E0A876;
  --amber-subtle: rgba(212, 145, 94, 0.10);
  --slate: #5A5D66;
  --mist: #E8E6E1;
  --graphite: #3D3F44;
  --danger: #C45C5C;

  /* Override Element Plus defaults */
  --el-color-primary: var(--sapphire);
  --el-color-primary-light-3: var(--sapphire-light);
  --el-color-primary-light-5: #8AABCF;
  --el-color-primary-light-7: #B5CBE4;
  --el-color-primary-light-8: #CDDAE9;
  --el-color-primary-light-9: #E4ECF4;
  --el-color-primary-dark-2: #3A5A87;
  --el-color-warning: var(--amber);
  --el-color-danger: var(--danger);
  --el-border-radius-base: 6px;
  --el-border-color: var(--mist);
  --el-border-color-light: #EDEBE6;
  --el-bg-color-page: var(--warm-bg);
  --el-fill-color-light: #F2F0EB;
  --el-font-family: 'Inter', 'Noto Serif SC', -apple-system, BlinkMacSystemFont, sans-serif;
  --el-text-color-primary: var(--graphite);
  --el-text-color-regular: var(--slate);
}

/* ===== Base Reset ===== */
*, *::before, *::after {
  box-sizing: border-box;
}

body {
  margin: 0;
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  color: var(--graphite);
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}

/* ===== Typography ===== */
h1, h2, h3, h4, h5, h6 {
  font-family: 'Noto Serif SC', serif;
  font-weight: 700;
  color: var(--ink);
  letter-spacing: -0.01em;
}

code, pre, kbd, samp {
  font-family: 'JetBrains Mono', 'Courier New', monospace;
}

/* ===== Element Plus Overrides ===== */
.el-card {
  border-color: var(--mist);
  border-radius: 8px;
  box-shadow: 0 1px 3px rgba(26, 28, 36, 0.04);
  transition: box-shadow 0.2s ease;
}

.el-card:hover {
  box-shadow: 0 2px 8px rgba(26, 28, 36, 0.07);
}

.el-card__header {
  font-family: 'Noto Serif SC', serif;
  font-weight: 500;
  font-size: 15px;
  color: var(--ink);
  border-bottom-color: var(--mist);
  padding: 16px 20px;
}

.el-input__wrapper {
  border-radius: 6px;
}

.el-select .el-input__wrapper {
  border-radius: 6px;
}

.el-tag {
  border-radius: 4px;
}

.el-table {
  --el-table-border-color: var(--mist);
  --el-table-header-bg-color: var(--cream);
  font-size: 13px;
}

.el-table th.el-table__cell {
  font-weight: 600;
  color: var(--graphite);
}

/* ===== Page Transitions ===== */
.page-enter-active,
.page-leave-active {
  transition: opacity 0.2s ease, transform 0.2s ease;
}

.page-enter-from {
  opacity: 0;
  transform: translateY(6px);
}

.page-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}

/* ===== Scrollbar ===== */
::-webkit-scrollbar {
  width: 6px;
  height: 6px;
}

::-webkit-scrollbar-track {
  background: transparent;
}

::-webkit-scrollbar-thumb {
  background: #C8C5BF;
  border-radius: 3px;
}

::-webkit-scrollbar-thumb:hover {
  background: #A8A5A0;
}

/* ===== Focus ===== */
:focus-visible {
  outline: 2px solid var(--sapphire);
  outline-offset: 2px;
}

/* ===== Reduced Motion ===== */
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
  }
}
</style>
