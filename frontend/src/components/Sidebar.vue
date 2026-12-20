<template>
  <div class="sidebar">
    <div class="brand">
      <div class="brand-mark"></div>
      <div class="brand-text">
        <span class="brand-name">{{ $t('sidebar.brandName') }}</span>
        <span class="brand-sub">{{ $t('sidebar.brandSub') }}</span>
      </div>
    </div>

    <nav class="nav-list">
      <router-link
        v-for="item in navItems"
        :key="item.path"
        :to="item.path"
        :class="['nav-item', { active: currentRoute === item.path }]"
      >
        <span class="nav-indicator"></span>
        <el-icon :size="18"><component :is="item.icon" /></el-icon>
        <span class="nav-label">{{ item.label }}</span>
      </router-link>
    </nav>

    <div class="sidebar-note" v-if="user">
      <div class="note-line"></div>
      <p>{{ $t('sidebar.note') }}</p>
    </div>

    <!-- 模型配置：单机模式下没有用户菜单，这里是唯一入口 -->
    <div class="llm-entry">
      <button class="llm-btn" @click="llmVisible = true">
        <el-icon :size="15"><Key /></el-icon>
        <span>{{ $t('llmConfig.menuLabel') }}</span>
      </button>
    </div>

    <!-- 用户信息区域：单机模式没有账号体系，整块隐藏 -->
    <div class="user-section" v-if="user && !singleUser">
      <div class="user-divider"></div>
      <button v-if="user.plan === 'free' && !singleUser" class="upgrade-btn" @click="upgradeVisible = true">
        <el-icon class="upgrade-icon"><StarFilled /></el-icon>
        <span class="upgrade-text">{{ $t('sidebar.upgradePro') }}</span>
        <span class="upgrade-arrow">›</span>
      </button>
      <div class="user-info">
        <el-dropdown trigger="click" @command="handleCommand">
          <span class="user-trigger">
            <div class="user-avatar">
              {{ user.display_name ? user.display_name[0] : user.username[0] }}
            </div>
            <div class="user-detail">
              <span class="user-name">{{ user.display_name || user.username }}</span>
              <span class="user-plan" :class="'plan-' + (user.plan || 'free')">
                {{ planLabel }}
              </span>
            </div>
            <svg class="chevron" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <polyline points="6 9 12 15 18 9"></polyline>
            </svg>
          </span>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="profile">
                <el-icon><User /></el-icon>{{ $t('sidebar.profile') }}
              </el-dropdown-item>
              <el-dropdown-item command="llm">
                <el-icon><Key /></el-icon>{{ $t('llmConfig.menuLabel') }}
              </el-dropdown-item>
              <el-dropdown-item v-if="!singleUser" divided command="logout">
                <el-icon><SwitchButton /></el-icon>{{ $t('sidebar.logout') }}
              </el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </div>

    <UpgradeDialog v-model="upgradeVisible" />
    <LlmSettingsDialog v-model="llmVisible" />
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { authApi, currentUser } from '../api/auth'
import { useI18n } from 'vue-i18n'
import UpgradeDialog from './UpgradeDialog.vue'
import LlmSettingsDialog from './LlmSettingsDialog.vue'
import { isSingleUser } from '../config'

const route = useRoute()
const router = useRouter()
const currentRoute = computed(() => route.path)

const user = currentUser
// 单机模式：无登录、无套餐、无支付，隐藏所有商业化入口
const singleUser = isSingleUser()
const { t } = useI18n()
const upgradeVisible = ref(false)
const llmVisible = ref(false)

// 其它页面（如文献库空状态）通过事件请求打开「模型配置」
const openLlmFromEvent = () => {
  llmVisible.value = true
}
onMounted(() => window.addEventListener('llm:open-settings', openLlmFromEvent))
onUnmounted(() => window.removeEventListener('llm:open-settings', openLlmFromEvent))

const navItems = computed(() => [
  { path: '/library', label: t('sidebar.navLibrary'), icon: 'FolderOpened' },
  { path: '/extraction', label: t('sidebar.navExtraction'), icon: 'Search' },
  { path: '/comparison', label: t('sidebar.navComparison'), icon: 'DataAnalysis' },
  { path: '/chat', label: t('sidebar.navChat'), icon: 'ChatDotRound' },
])

const planLabel = computed(() => {
  const plan = user.value?.plan || 'free'
  const labels = { free: t('sidebar.planFree'), pro: t('sidebar.planPro'), enterprise: t('sidebar.planEnterprise') }
  return labels[plan] || t('sidebar.planFree')
})

const handleCommand = (command) => {
  if (command === 'profile') {
    router.push('/profile')
  } else if (command === 'llm') {
    llmVisible.value = true
  } else if (command === 'logout') {
    ElMessageBox.confirm(t('sidebar.logoutConfirm'), t('sidebar.logoutTitle'), { confirmButtonText: t('common.confirm'), cancelButtonText: t('common.cancel'),
      type: 'warning',
    }).then(() => {
      authApi.logout()
      ElMessage.success(t('sidebar.logoutSuccess'))
      router.push('/login')
    }).catch(() => {})
  }
}
</script>

<style scoped>
.sidebar {
  height: 100%;
  padding: 0;
  color: #fff;
  display: flex;
  flex-direction: column;
  background: var(--ink);
}

/* Brand */
.brand {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 24px 20px 20px;
}

.brand-mark {
  width: 4px;
  height: 28px;
  background: var(--amber);
  border-radius: 2px;
  flex-shrink: 0;
}

.brand-text {
  display: flex;
  flex-direction: column;
}

.brand-name {
  font-family: 'Noto Serif SC', serif;
  font-weight: 700;
  font-size: 16px;
  letter-spacing: 0.02em;
  color: #F0EEEA;
}

.brand-sub {
  font-size: 11px;
  color: #6B6E78;
  margin-top: 2px;
  letter-spacing: 0.02em;
}

/* Navigation */
.nav-list {
  padding: 8px 0;
  flex: 1;
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 20px 10px 16px;
  margin: 2px 0;
  text-decoration: none;
  color: #8B8E98;
  font-size: 14px;
  font-weight: 500;
  transition: all 0.15s ease;
  position: relative;
  cursor: pointer;
}

.nav-item:hover {
  color: #C8C5BF;
  background: rgba(255, 255, 255, 0.03);
}

.nav-indicator {
  position: absolute;
  left: 0;
  top: 50%;
  transform: translateY(-50%);
  width: 3px;
  height: 0;
  background: var(--amber);
  border-radius: 0 2px 2px 0;
  transition: height 0.2s ease;
}

.nav-item.active {
  color: #F0EEEA;
  background: rgba(255, 255, 255, 0.05);
}

.nav-item.active .nav-indicator {
  height: 20px;
}

.nav-item .el-icon {
  opacity: 0.6;
  transition: opacity 0.15s ease;
}

.nav-item.active .el-icon,
.nav-item:hover .el-icon {
  opacity: 1;
}

.nav-label {
  line-height: 1;
}

/* Sidebar note */
.sidebar-note {
  padding: 0 20px;
  margin-bottom: 8px;
}

.note-line {
  height: 1px;
  background: #2E3039;
  margin-bottom: 12px;
}

.sidebar-note p {
  font-size: 11px;
  color: #555862;
  line-height: 1.6;
  margin: 0;
}

/* Upgrade CTA */
.upgrade-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  margin-bottom: 12px;
  padding: 10px 12px;
  border: none;
  border-radius: 8px;
  background: linear-gradient(135deg, var(--amber) 0%, #E8B27C 100%);
  color: #fff;
  font-size: 13px;
  font-weight: 600;
  letter-spacing: 0.02em;
  cursor: pointer;
  transition: transform 0.15s ease, box-shadow 0.15s ease, filter 0.15s ease;
  box-shadow: 0 2px 12px rgba(212, 145, 94, 0.35);
}

.upgrade-btn:hover {
  transform: translateY(-1px);
  box-shadow: 0 4px 18px rgba(212, 145, 94, 0.5);
  filter: brightness(1.04);
}

.upgrade-btn:active {
  transform: translateY(0);
  box-shadow: 0 2px 10px rgba(212, 145, 94, 0.35);
}

.upgrade-icon {
  font-size: 15px;
}

.upgrade-arrow {
  margin-left: auto;
  font-size: 16px;
  line-height: 1;
  opacity: 0.85;
}

/* User section */
.user-section {
  padding: 0 12px 16px;
  margin-top: auto;
}

.user-divider {
  height: 1px;
  background: #2E3039;
  margin: 0 8px 12px;
}

.user-trigger {
  display: flex;
  align-items: center;
  gap: 10px;
  cursor: pointer;
  padding: 8px;
  border-radius: 8px;
  transition: background 0.15s ease;
}

.user-trigger:hover {
  background: rgba(255, 255, 255, 0.05);
}

.user-avatar {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  background: linear-gradient(135deg, var(--sapphire), #6B5B95);
  color: #fff;
  font-weight: 600;
  font-size: 14px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.user-detail {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
}

.user-name {
  font-size: 13px;
  color: #E0DDD8;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.user-plan {
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 3px;
  margin-top: 3px;
  width: fit-content;
  font-weight: 500;
  letter-spacing: 0.03em;
}

.plan-free {
  background: #2E3039;
  color: #6B6E78;
}

.plan-pro {
  background: var(--amber);
  color: #fff;
}

.plan-enterprise {
  background: var(--sapphire);
  color: #fff;
}

.chevron {
  color: #555862;
  flex-shrink: 0;
  transition: transform 0.15s ease;
}

.user-trigger:hover .chevron {
  color: #8B8E98;
}

/* 模型配置入口（单机模式下的唯一设置入口） */
.llm-entry {
  padding: 0 16px 10px;
  margin-top: auto;
}

.llm-btn {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 8px 10px;
  background: transparent;
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 6px;
  color: rgba(255, 255, 255, 0.72);
  font-size: 13px;
  cursor: pointer;
  transition: background 0.2s ease, color 0.2s ease, border-color 0.2s ease;
}

.llm-btn:hover {
  background: rgba(255, 255, 255, 0.07);
  border-color: rgba(255, 255, 255, 0.24);
  color: #fff;
}
</style>
