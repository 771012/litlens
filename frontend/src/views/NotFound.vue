<template>
  <div class="not-found">
    <h1>{{ t('notFoundPage.title') }}</h1>
    <p>{{ t('notFoundPage.description') }}</p>
    <el-button type="primary" @click="goHome">{{ t('notFoundPage.backHome') }}</el-button>
  </div>
</template>

<script setup>
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

// 落地页由后端直接返回静态 HTML，不在 SPA 路由内，所以整页跳转
function goHome() {
  window.location.href = '/'
}
</script>

<style scoped>
.not-found {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  min-height: 60vh;
}
.not-found h1 {
  font-size: 22px;
  margin: 0;
}
.not-found p {
  color: var(--el-text-color-secondary);
  margin: 0;
}
</style>
