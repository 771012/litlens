<template>
  <div class="profile-page">
    <div class="page-header">
      <div class="page-header-bar"></div>
      <h2>{{ $t('profile.title') }}</h2>
    </div>

    <el-tabs v-model="activeTab" @tab-click="handleTabClick">
      <!-- 基本资料 -->
      <el-tab-pane :label="$t('profile.tabProfile')" name="profile">
        <el-card>
          <el-form :model="profileForm" label-width="100px" style="max-width: 500px">
            <el-form-item :label="$t('profile.username')">
              <el-input :value="user?.username" disabled />
            </el-form-item>
            <el-form-item :label="$t('profile.email')">
              <el-input :value="user?.email" disabled />
            </el-form-item>
            <el-form-item :label="$t('profile.displayName')">
              <el-input v-model="profileForm.display_name" :placeholder="$t('profile.displayNamePlaceholder')" />
            </el-form-item>
            <el-form-item :label="$t('profile.currentPlan')">
              <el-tag :type="planType">{{ planLabel }}</el-tag>
            </el-form-item>
            <el-form-item :label="$t('profile.planExpiresAt')">
              <span class="plan-expires" :class="{ 'is-expired': planExpiresInfo.expired }">
                {{ planExpiresInfo.text }}
              </span>
            </el-form-item>
            <el-form-item :label="$t('profile.registeredAt')">
              <span>{{ formatDate(user?.created_at) }}</span>
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="saving" @click="handleSaveProfile">
                {{ $t('profile.saveChanges') }}
              </el-button>
            </el-form-item>
          </el-form>
        </el-card>
      </el-tab-pane>

      <!-- 用量统计 -->
      <el-tab-pane :label="$t('profile.tabUsage')" name="usage">
        <el-card>
          <div v-if="usageLoading" style="text-align: center; padding: 40px">
            <el-icon class="loading-spin" :size="32"><Loading /></el-icon>
          </div>
          <div v-else>
            <div v-for="group in usageGroups" :key="group.title" class="usage-group">
              <div class="usage-group-title">{{ group.title }}</div>
              <el-row :gutter="20">
                <el-col :span="8" v-for="item in group.items" :key="item.key">
                  <el-card shadow="hover" class="usage-card">
                    <div class="usage-label">{{ item.label }}</div>
                    <template v-if="item.hasProgress">
                      <div class="usage-value">{{ item.used }} / {{ item.displayLimit }}</div>
                      <el-progress
                        :percentage="item.percentage"
                        :color="item.color"
                        :stroke-width="6"
                        :show-text="false"
                      />
                      <div v-if="item.statusText" class="usage-status" :class="item.statusClass">
                        {{ item.statusText }}
                      </div>
                    </template>
                    <template v-else>
                      <div class="usage-value">{{ item.display }}</div>
                    </template>
                  </el-card>
                </el-col>
              </el-row>
            </div>

            <!-- 升级提示 -->
            <div class="upgrade-hint">
              <el-alert
                :title="$t('profile.upgradeHintTitle')"
                :description="upgradeDesc"
                type="info"
                show-icon
                :closable="false"
              />
              <div class="upgrade-actions">
                <el-button
                  v-if="user?.plan === 'free'"
                  type="primary"
                  size="small"
                  @click="openUpgrade"
                >
                  {{ $t('profile.applyUpgrade') }}
                </el-button>
                <el-button
                  v-if="user?.plan === 'free'"
                  type="success"
                  size="small"
                  @click="goPayment"
                >
                  {{ $t('payment.goPay') }}
                </el-button>
              </div>
            </div>
          </div>
        </el-card>
      </el-tab-pane>

      <!-- 历史订单 -->
      <el-tab-pane :label="$t('profile.tabOrders')" name="orders">
        <el-card>
          <el-alert
            :title="$t('payment.refundRuleTitle')"
            type="info"
            :closable="false"
            show-icon
            class="refund-rule-alert"
          >
            <ul class="refund-rule-list">
              <li>{{ $t('payment.refundRuleUnused') }}</li>
              <li>{{ $t('payment.refundRuleUsed') }}</li>
              <li>{{ $t('payment.refundRuleRevoke') }}</li>
              <li>{{ $t('payment.refundRuleLimit') }}</li>
            </ul>
          </el-alert>
          <div v-if="ordersLoading" style="text-align: center; padding: 40px">
            <el-icon class="loading-spin" :size="32"><Loading /></el-icon>
          </div>
          <el-table
            v-else-if="orders.length"
            :data="orders"
            size="small"
            border
            style="width: 100%"
          >
            <el-table-column prop="out_trade_no" :label="$t('payment.orderNo')" min-width="170" show-overflow-tooltip />
            <el-table-column prop="description" :label="$t('payment.selectPlan')" min-width="100" show-overflow-tooltip />
            <el-table-column :label="$t('payment.orderAmount')" width="90" align="center">
              <template #default="{ row }">¥{{ (row.amount_fen / 100).toFixed(2) }}</template>
            </el-table-column>
            <el-table-column :label="$t('payment.channelLabel')" width="90" align="center">
              <template #default="{ row }">
                {{ row.channel === 'alipay' ? $t('payment.channelAlipay') : $t('payment.channelWechat') }}
              </template>
            </el-table-column>
            <el-table-column :label="$t('profile.orderPeriod')" width="90" align="center">
              <template #default="{ row }">{{ orderPeriodText(row) }}</template>
            </el-table-column>
            <el-table-column :label="$t('profile.orderExpire')" width="150" align="center">
              <template #default="{ row }">{{ row.plan_expires_at ? formatTime(row.plan_expires_at) : '-' }}</template>
            </el-table-column>
            <el-table-column :label="$t('payment.orderStatus')" width="90" align="center">
              <template #default="{ row }">
                <el-tag :type="orderTagType(row.status)">{{ orderStatusText(row.status) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column :label="$t('payment.refundStatus')" width="100" align="center">
              <template #default="{ row }">
                <el-tag v-if="latestRefund(row)" :type="refundTagType(refundDisplayStatus(row))">
                  {{ refundStatusText(refundDisplayStatus(row)) }}
                </el-tag>
                <span v-else>-</span>
              </template>
            </el-table-column>
            <el-table-column :label="$t('payment.refundEligibility')" width="130" align="center">
              <template #default="{ row }">
                <el-tag v-if="row.status === 'PAID' && row.refundable" type="success" effect="plain">
                  {{ $t('payment.refundEligible') }}
                </el-tag>
                <el-tag v-else-if="row.status === 'PAID'" type="info" effect="plain">
                  {{ $t('payment.refundNotEligible') }}
                </el-tag>
                <span v-else>-</span>
              </template>
            </el-table-column>
            <el-table-column :label="$t('payment.orderTime')" width="150" align="center">
              <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
            </el-table-column>
            <el-table-column :label="$t('common.actions')" width="100" align="center" fixed="right">
              <template #default="{ row }">
                <el-button
                  v-if="row.status === 'PAID' && row.refundable && !latestRefund(row)"
                  type="danger"
                  plain
                  size="small"
                  :loading="refundingId === row.id"
                  @click="handleRefund(row)"
                >
                  {{ $t('payment.refundOrder') }}
                </el-button>
                <el-tooltip
                  v-else-if="row.status === 'PAID' && !row.refundable"
                  :content="$t('payment.refundUsedDenied')"
                >
                  <el-button type="danger" plain size="small" disabled>
                    {{ $t('payment.refundOrder') }}
                  </el-button>
                </el-tooltip>
              </template>
            </el-table-column>
          </el-table>
          <el-empty v-else :description="$t('payment.noOrders')" />
        </el-card>
      </el-tab-pane>

      <!-- 修改密码 -->
      <el-tab-pane :label="$t('profile.tabPassword')" name="password">
        <el-card>
          <el-form :model="passwordForm" label-width="100px" style="max-width: 500px">
            <el-form-item :label="$t('profile.oldPassword')">
              <el-input v-model="passwordForm.old_password" type="password" show-password />
            </el-form-item>
            <el-form-item :label="$t('profile.newPassword')">
              <el-input v-model="passwordForm.new_password" type="password" :placeholder="$t('profile.newPasswordPlaceholder')" show-password />
            </el-form-item>
            <el-form-item :label="$t('profile.confirmNewPassword')">
              <el-input v-model="passwordForm.confirm_password" type="password" show-password />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="changingPwd" @click="handleChangePassword">
                {{ $t('profile.changePassword') }}
              </el-button>
            </el-form-item>
          </el-form>
        </el-card>
      </el-tab-pane>

      <!-- 注销账号 -->
      <el-tab-pane :label="$t('profile.tabAccount')" name="account">
        <el-card class="danger-zone">
          <h3 class="danger-title">{{ $t('profile.deleteAccountTitle') }}</h3>
          <p class="danger-desc">{{ $t('profile.deleteAccountDesc') }}</p>
          <el-button type="danger" plain :loading="deleting" @click="handleDeleteAccount">
            {{ $t('profile.deleteAccount') }}
          </el-button>
        </el-card>
      </el-tab-pane>
    </el-tabs>

    <UpgradeDialog v-model="upgradeVisible" />
  </div>
</template>


<script setup>
import { ref, reactive, computed, onMounted, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { authApi, currentUser } from '../api/auth'
import { paymentApi } from '../api/payment'
import UpgradeDialog from '../components/UpgradeDialog.vue'
import { useI18n } from 'vue-i18n'
import { getLocale } from '../i18n'

const { t } = useI18n()

const route = useRoute()
const router = useRouter()
const activeTab = ref(route.query.tab || 'profile')
const user = currentUser
const saving = ref(false)
const changingPwd = ref(false)
const deleting = ref(false)
const usageLoading = ref(false)
const usageData = ref({})
const upgradeVisible = ref(false)
const ordersLoading = ref(false)
const orders = ref([])
const refundsByOrder = ref({})
const refundingId = ref('')

const goPayment = () => {
  router.push('/payment')
}

const profileForm = reactive({
  display_name: user.value?.display_name || '',
})

const passwordForm = reactive({
  old_password: '',
  new_password: '',
  confirm_password: '',
})

const planLabel = computed(() => {
  const plan = user.value?.plan || 'free'
  const labels = { free: t('profile.planFree'), pro: t('profile.planPro'), enterprise: t('profile.planEnterprise') }
  return labels[plan] || t('profile.planFree')
})

const planType = computed(() => {
  const plan = user.value?.plan || 'free'
  return plan === 'pro' ? 'warning' : plan === 'enterprise' ? '' : 'info'
})

const planExpiresInfo = computed(() => {
  const plan = user.value?.plan || 'free'
  const expires = user.value?.plan_expires_at || ''
  if (plan === 'free') {
    if (expires && isPastDate(expires)) {
      return { text: t('profile.planExpiresExpired', { date: formatDate(expires) }), expired: true }
    }
    return { text: t('profile.planExpiresFree'), expired: false }
  }
  if (!expires) return { text: t('profile.planExpiresNever'), expired: false }
  return { text: formatDate(expires), expired: false }
})

const formatLimit = (limit) => {
  if (limit === undefined || limit === null) return '-'
  if (limit >= 999999) return t('profile.unlimited')
  return String(limit)
}

const buildUsageItem = (u, key, label, opts = {}) => {
  const item = u[key] || {}
  const limit = item.limit || 0
  const used = item.used || 0
  const unlimited = limit >= 999999
  const hasProgress = !opts.static && !unlimited
  const ratio = unlimited || limit <= 0 ? 0 : used / limit
  const percentage = unlimited || limit <= 0 ? 0 : Math.min(100, Math.round(ratio * 100))
  let color = '#409eff'
  let statusText = ''
  let statusClass = ''
  if (hasProgress) {
    if (used >= limit) {
      color = '#C45C5C'
      statusText = t('profile.statusExhausted')
      statusClass = 'is-exhausted'
    } else if (ratio >= 0.8) {
      color = '#e6a23c'
      statusText = t('profile.statusNear')
      statusClass = 'is-near'
    }
  }
  return {
    key,
    label,
    used,
    limit,
    displayLimit: formatLimit(limit),
    hasProgress,
    percentage,
    color,
    statusText,
    statusClass,
    display: opts.display ? opts.display(limit) : formatLimit(limit),
  }
}

const usageGroups = computed(() => {
  const u = usageData.value?.usage || {}
  return [
    {
      title: t('profile.groupStorage'),
      items: [
        buildUsageItem(u, 'papers', t('profile.itemPapers')),
        buildUsageItem(u, 'chat_sessions', t('profile.itemSessions')),
      ],
    },
    {
      title: t('profile.groupDaily'),
      items: [
        buildUsageItem(u, 'extractions_per_day', t('profile.itemTodayExtraction')),
        buildUsageItem(u, 'comparisons_per_day', t('profile.itemTodayComparison')),
        buildUsageItem(u, 'chat_messages_per_day', t('profile.itemTodayChat')),
      ],
    },
    {
      title: t('profile.groupSingle'),
      items: [
        buildUsageItem(u, 'papers_per_comparison', t('profile.itemPapersPerComparison'), { static: true, display: (l) => t('profile.perTime', { count: l }) }),
        buildUsageItem(u, 'papers_per_chat', t('profile.itemPapersPerChat'), { static: true, display: (l) => t('profile.perTime', { count: l }) }),
      ],
    },
    {
      title: t('profile.groupPerPaper'),
      items: [
        buildUsageItem(u, 'max_file_size_mb', t('profile.itemMaxFileSize'), { static: true, display: (l) => t('profile.mbUnit', { count: l }) }),
        buildUsageItem(u, 'max_pages_per_paper', t('profile.itemMaxPages'), { static: true, display: (l) => t('profile.pagesUnit', { count: l }) }),
      ],
    },
    {
      title: t('profile.groupPro'),
      items: [
        buildUsageItem(u, 'custom_templates', t('profile.itemCustomTemplates'), { static: true, display: (l) => t('profile.countUnit', { count: l }) }),
        buildUsageItem(u, 'max_categories_per_template', t('profile.itemMaxCategories'), { static: true, display: (l) => t('profile.countUnit', { count: l }) }),
        buildUsageItem(u, 'max_fields_per_category', t('profile.itemMaxFields'), { static: true, display: (l) => t('profile.countUnit', { count: l }) }),
      ],
    },
  ]
})

const upgradeDesc = computed(() => {
  const al = usageData.value?.all_limits || {}
  const pro = al.pro || {}
  if (!Object.keys(pro).length) {
    return t('profile.upgradeDescFallback')
  }
  return t('profile.upgradeDesc', { papers: formatLimit(pro.papers), extractions: formatLimit(pro.extractions_per_day), comparisons: formatLimit(pro.comparisons_per_day), chats: formatLimit(pro.chat_messages_per_day) })
})

const handleTabClick = (tab) => {
  authApi.refreshUser()
  if (tab.paneName === 'usage') {
    loadUsage()
  } else if (tab.paneName === 'orders') {
    loadOrders()
  }
}

const handleSaveProfile = async () => {
  saving.value = true
  try {
    await authApi.updateProfile({ display_name: profileForm.display_name })
    ElMessage.success(t('profile.msgProfileUpdated'))
  } catch (error) {
    ElMessage.error(t('profile.msgUpdateFailed', { msg: error.message }))
  } finally {
    saving.value = false
  }
}

const handleChangePassword = async () => {
  if (!passwordForm.old_password || !passwordForm.new_password) {
    ElMessage.warning(t('profile.msgFillPasswords'))
    return
  }
  if (passwordForm.new_password !== passwordForm.confirm_password) {
    ElMessage.warning(t('profile.msgPasswordMismatch'))
    return
  }
  if (passwordForm.new_password.length < 6) {
    ElMessage.warning(t('profile.msgPasswordMin'))
    return
  }
  changingPwd.value = true
  try {
    await authApi.changePassword(passwordForm.old_password, passwordForm.new_password)
    ElMessage.success(t('profile.msgPasswordChanged'))
    passwordForm.old_password = ''
    passwordForm.new_password = ''
    passwordForm.confirm_password = ''
  } catch (error) {
    ElMessage.error(error.message || t('profile.msgChangeFailed'))
  } finally {
    changingPwd.value = false
  }
}

const handleDeleteAccount = async () => {
  try {
    await ElMessageBox.confirm(t('profile.deleteAccountConfirm'), t('profile.deleteAccountConfirmTitle'), {
      type: 'warning',
      confirmButtonText: t('common.confirm'),
      cancelButtonText: t('common.cancel'),
    })
  } catch {
    return
  }

  let password = ''
  try {
    const res = await ElMessageBox.prompt(t('profile.deletePasswordPrompt'), t('profile.deleteAccountConfirmTitle'), {
      inputType: 'password',
      inputPlaceholder: t('profile.deletePasswordPlaceholder'),
      confirmButtonText: t('common.confirm'),
      cancelButtonText: t('common.cancel'),
      inputValidator: (value) => (value ? true : t('profile.deletePasswordRequired')),
    })
    password = res.value
  } catch {
    return
  }

  deleting.value = true
  try {
    await authApi.deleteAccount(password)
    ElMessage.success(t('profile.msgAccountDeleted'))
    authApi.logout()
    router.push('/login')
  } catch (error) {
    ElMessage.error(error.message || t('profile.msgDeleteFailed'))
  } finally {
    deleting.value = false
  }
}

const openUpgrade = () => {
  upgradeVisible.value = true
}

const loadUsage = async () => {
  usageLoading.value = true
  try {
    usageData.value = await authApi.getUsage()
  } catch (error) {
    ElMessage.error(t('profile.msgLoadUsageFailed'))
  } finally {
    usageLoading.value = false
  }
}

// 套餐被管理端调整或会员到期时，刷新用量页展示
const handleUserChanged = (event) => {
  const previousPlan = event?.detail?.previous?.plan ?? null
  const currentPlan = event?.detail?.current?.plan ?? null
  if (previousPlan !== currentPlan) {
    loadUsage()
  }
}

onMounted(() => window.addEventListener('user:changed', handleUserChanged))
onUnmounted(() => window.removeEventListener('user:changed', handleUserChanged))

const orderStatusText = (status) => {
  const map = {
    PENDING: t('payment.statusPENDING'),
    PAID: t('payment.statusPAID'),
    CLOSED: t('payment.statusCLOSED'),
    REFUNDED: t('payment.statusREFUNDED'),
  }
  return map[status] || t('payment.statusUnknown')
}

const orderTagType = (status) => {
  const map = { PENDING: 'warning', PAID: 'success', CLOSED: 'info', REFUNDED: 'info' }
  return map[status] || 'info'
}

const orderPeriodText = (row) => {
  const map = {
    monthly: t('payment.periodMonthly'),
    half_yearly: t('payment.periodHalfYearly'),
    yearly: t('payment.periodYearly'),
    once: t('payment.periodOnce'),
  }
  return map[row.period] || t('payment.periodOnce')
}

const refundStatusText = (status) => {
  const map = {
    PROCESSING: t('payment.refundStatusPROCESSING'),
    SUCCESS: t('payment.refundStatusSUCCESS'),
    CLOSED: t('payment.refundStatusCLOSED'),
    ABNORMAL: t('payment.refundStatusABNORMAL'),
  }
  return map[status] || status || '-'
}

const refundTagType = (status) => {
  const map = { PROCESSING: 'warning', SUCCESS: 'success', CLOSED: 'info', ABNORMAL: 'danger' }
  return map[status] || 'info'
}

const latestRefund = (order) => {
  const list = refundsByOrder.value[order.id] || []
  return list.length ? list[list.length - 1] : null
}

const loadOrders = async () => {
  ordersLoading.value = true
  try {
    const data = await paymentApi.getOrders()
    orders.value = data.orders || []
    const refundMap = {}
    await Promise.all(
      orders.value.map(async (order) => {
        try {
          const res = await paymentApi.listRefunds(order.id)
          refundMap[order.id] = res.refunds || []
        } catch (e) {
          refundMap[order.id] = []
        }
      })
    )
    refundsByOrder.value = refundMap
  } catch (error) {
    ElMessage.error(error.message || t('payment.loadOrdersFailed'))
  } finally {
    ordersLoading.value = false
  }
  await syncPendingRefunds()
}

const handleRefund = async (order) => {
  try {
    await ElMessageBox.confirm(t('payment.refundConfirm'), t('payment.refundTitle'), {
      type: 'warning',
      confirmButtonText: t('payment.refundOrder'),
      cancelButtonText: t('common.cancel'),
    })
  } catch (e) {
    return // 用户取消
  }
  refundingId.value = order.id
  try {
    // 受理即生效：后端已撤销该订单会员时长，这里立即提示退款成功并刷新状态
    await paymentApi.refundOrder(order.id, t('payment.refundDefaultReason'))
    ElMessage.success(t('payment.msgRefunded'))
    await authApi.refreshUser()
    await loadOrders()
  } catch (error) {
    ElMessage.error(error.message || t('payment.queryFailed', { msg: '' }))
  } finally {
    refundingId.value = ''
  }
}

// 退款查单：确认渠道侧最终状态，后端确认成功后会自动撤销该单会员时长
const checkRefund = async (orderId, refundId) => {
  try {
    const res = await paymentApi.queryRefund(orderId, refundId)
    return (res && res.refund) || null
  } catch (e) {
    return null
  }
}

// 打开订单页时顺带对账处理中的退款单，避免会员状态停留在旧值
let syncingRefunds = false
const syncPendingRefunds = async () => {
  if (syncingRefunds) return
  const pending = orders.value
    .map((order) => ({ order, refund: latestRefund(order) }))
    .filter((item) => item.refund && item.refund.status === 'PROCESSING')
  if (!pending.length) return
  syncingRefunds = true
  try {
    let changed = false
    await Promise.all(pending.map(async ({ order, refund }) => {
      const updated = await checkRefund(order.id, refund.id)
      if (updated && updated.status !== 'PROCESSING') changed = true
    }))
    if (changed) {
      await authApi.refreshUser()
      await loadOrders()
    }
  } finally {
    syncingRefunds = false
  }
}

// 用户视角：申请受理即视为退款成功，款项几分钟内到账（渠道状态由后台对账）
const refundDisplayStatus = (row) => {
  const refund = latestRefund(row)
  if (!refund) return ''
  if (row.status === 'REFUNDED' && refund.status === 'PROCESSING') return 'SUCCESS'
  return refund.status
}

const formatDate = (dateStr) => {
  if (!dateStr) return '-'
  try {
    return new Date(dateStr).toLocaleDateString(getLocale() === 'zh' ? 'zh-CN' : 'en-US')
  } catch (e) {
    return dateStr
  }
}

const isPastDate = (dateStr) => {
  const ts = Date.parse(dateStr)
  return !Number.isNaN(ts) && ts < Date.now()
}

const formatTime = (value) => {
  if (!value) return '-'
  return String(value).replace('T', ' ').slice(0, 19)
}

onMounted(() => {
  authApi.refreshUser()
  if (activeTab.value === 'usage') {
    loadUsage()
  } else if (activeTab.value === 'orders') {
    loadOrders()
  }
})
</script>

<style scoped>
.profile-page {
  max-width: 900px;
}

.page-header {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 6px;
}

.page-header-bar {
  width: 4px;
  height: 24px;
  background: var(--amber);
  border-radius: 2px;
  flex-shrink: 0;
}

.page-header h2 {
  font-family: 'Noto Serif SC', serif;
  font-size: 20px;
  font-weight: 700;
  color: var(--ink);
  margin: 0;
}

.usage-group {
  margin-bottom: 24px;
}

.usage-group-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--ink);
  margin-bottom: 10px;
  padding-left: 8px;
  border-left: 3px solid var(--amber);
}

.usage-card {
  text-align: center;
  margin-bottom: 12px;
}

.usage-status {
  margin-top: 8px;
  font-size: 12px;
}

.usage-status.is-near {
  color: var(--amber);
}

.usage-status.is-exhausted {
  color: var(--danger);
}

.plan-expires.is-expired {
  color: var(--amber);
}

.upgrade-hint {
  margin-top: 8px;
}

.upgrade-actions {
  margin-top: 12px;
  display: flex;
  align-items: center;
  gap: 12px;
}

.upgrade-dialog-desc {
  margin: 0 0 14px;
  color: var(--slate);
  font-size: 13px;
}

.upgrade-request-status {
  margin-top: 14px;
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 13px;
  color: var(--slate);
}

.upgrade-request-time {
  color: var(--mist);
  font-size: 12px;
}

.upgrade-dialog-actions {
  margin-top: 18px;
  text-align: right;
}

.usage-label {
  color: var(--slate);
  font-size: 13px;
  margin-bottom: 8px;
}

.usage-value {
  font-size: 22px;
  font-weight: bold;
  color: var(--ink);
  margin-bottom: 12px;
}

.upgrade-hint {
  margin-top: 20px;
}

.loading-spin {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
.danger-zone {
  border: 1px solid #f0c0c0;
  border-radius: 8px;
  padding: 16px 20px;
  background: #fff8f8;
}

.danger-title {
  margin: 0 0 8px;
  color: #C45C5C;
  font-size: 16px;
  font-weight: 600;
}

.danger-desc {
  margin: 0 0 16px;
  color: var(--slate);
  font-size: 13px;
  line-height: 1.6;
}

.refund-rule-alert {
  margin-bottom: 12px;
}

.refund-rule-list {
  margin: 4px 0 0;
  padding-left: 18px;
  line-height: 1.7;
  font-size: 13px;
}
</style>
