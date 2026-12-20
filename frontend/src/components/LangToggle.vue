<template>
  <div class="lang-toggle" :title="locale === 'zh' ? 'Switch to English' : '切换到中文'" @click="toggleLang">
    <span class="lang-opt">{{ locale === 'zh' ? 'EN' : '中文' }}</span>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { getLocale, setLocale } from '../i18n'

const locale = computed(() => getLocale())
const toggleLang = () => setLocale(locale.value === 'zh' ? 'en' : 'zh')
</script>

<style scoped>
.lang-toggle {
  position: fixed;
  top: 24px;
  right: 84px;
  z-index: 1000;
  display: flex;
  align-items: center;
  justify-content: center;
  min-width: 64px;
  height: 48px;
  padding: 0 18px;
  background: rgba(255, 255, 255, 0.9);
  border: 1px solid var(--mist);
  border-radius: 24px;
  box-shadow: 0 4px 12px rgba(26, 28, 36, 0.12);
  cursor: pointer;
  user-select: none;
  transition: all 0.2s ease;
}

.lang-toggle:hover {
  transform: translateY(-1px);
  box-shadow: 0 6px 16px rgba(26, 28, 36, 0.18);
}

.lang-opt {
  font-size: 14px;
  font-weight: 600;
  color: var(--sapphire);
  letter-spacing: 0.02em;
}
</style>