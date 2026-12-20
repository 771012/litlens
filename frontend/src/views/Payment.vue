<template>
  <div class="payment-page">
    <div class="page-header">
      <div class="page-header-bar"></div>
      <h2>{{ $t('payment.title') }}</h2>
    </div>

    <el-alert
      v-if="notConfigured"
      :title="notConfiguredText"
      type="warning"
      :closable="false"
      show-icon
      style="margin-bottom: 16px"
    />

    <el-row :gutter="16">
      <el-col :xs="24" :sm="10">
        <el-card>
          <template #header>{{ $t('payment.selectPlan') }}</template>
          <el-radio-group v-model="selectedPlan" class="pay-plan-group">
            <el-radio-button v-for="p in plans" :key="p.plan" :value="p.plan">
              {{ p.name }}
            </el-radio-button>
          </el-radio-group>
          <el-radio-group v-if="selectedPlanPeriods.length" v-model="selectedPeriod" class="pay-plan-group">
            <el-radio-button v-for="per in selectedPlanPeriods" :key="per.period" :value="per.period">
              {{ per.name }} — ¥{{ Number(per.price_yuan).toFixed(2) }}
            </el-radio-button>
          </el-radio-group>
          <p v-if="selectedPeriodDesc" class="pay-plan-desc">{{ selectedPeriodDesc }}</p>
          <el-radio-group v-model="selectedChannel" class="pay-channel-group">
            <el-radio-button
              v-for="ch in channels"
              :key="ch"
              :value="ch"
            >
              {{ ch === 'alipay' ? $t('payment.channelAlipay') : $t('payment.channelWechat') }}
            </el-radio-button>
          </el-radio-group>
          <el-alert
            :title="$t('payment.planExpireHint')"
            type="info"
            :closable="false"
            show-icon
            style="margin-top: 12px"
          />
          <div class="pay-create-actions">
            <el-button type="primary" :loading="creating" @click="handleCreate">
              {{ $t('payment.createOrder') }}
            </el-button>
          </div>
        </el-card>
      </el-col>

      <el-col :xs="24" :sm="14">
        <el-card>
          <template #header>{{ $t('payment.orderStatus') }}</template>
          <div v-if="currentOrder" class="pay-qr-area">
            <img v-if="qrDataUrl && currentOrder.status === 'PENDING'" :src="qrDataUrl" class="pay-qr" alt="QR code" />
            <div class="pay-status-row">
              <el-tag :type="statusTagType">{{ statusText }}</el-tag>
            </div>
            <p v-if="currentOrder.status === 'PENDING'">{{ scanHint }}</p>
            <p class="pay-amount">
              {{ $t('payment.orderAmount') }}: ¥{{ (currentOrder.amount_fen / 100).toFixed(2) }}
            </p>
            <p class="pay-meta">{{ $t('payment.orderNo') }}: {{ currentOrder.out_trade_no }}</p>
            <p class="pay-meta">{{ $t('payment.orderTime') }}: {{ formatTime(currentOrder.created_at) }}</p>

            <div v-if="currentOrder.status === 'PENDING'" class="pay-actions">
              <el-button :loading="querying" @click="handleQuery">{{ $t('payment.refresh') }}</el-button>
              <el-button @click="handleClose">{{ $t('payment.closeOrder') }}</el-button>
              <el-button v-if="isMock" type="success" :loading="paying" @click="handleMockPay">
                {{ $t('payment.mockPay') }}
              </el-button>
            </div>
            <div v-else-if="currentOrder.status === 'PAID'" class="pay-actions">
              <el-button type="danger" plain :loading="refunding" @click="handleRefund">
                {{ $t('payment.refundOrder') }}
              </el-button>
            </div>

            <el-alert
              v-if="isMock"
              :title="$t('payment.mockHint')"
              type="info"
              :closable="false"
              show-icon
              style="margin-top: 12px"
            />

            <div v-if="refunds.length" class="pay-refunds">
              <el-divider />
              <div class="pay-refunds-title">{{ $t('payment.refundsTitle') }}</div>
              <el-table :data="refunds" size="small" border>
                <el-table-column prop="out_refund_no" :label="$t('payment.refundNo')" min-width="180" />
                <el-table-column :label="$t('payment.refundAmount')" width="110" align="center">
                  <template #default="{ row }">¥{{ (row.refund_fen / 100).toFixed(2) }}</template>
                </el-table-column>
                <el-table-column :label="$t('payment.orderStatus')" width="110" align="center">
                  <template #default="{ row }">
                    <el-tag :type="refundStatusTagType(refundDisplayStatus(row))">
                      {{ refundStatusText(refundDisplayStatus(row)) }}
                    </el-tag>
                  </template>
                </el-table-column>
              </el-table>
            </div>
          </div>
          <el-empty v-else :description="$t('payment.noOrders')" />
        </el-card>
      </el-col>
    </el-row>

    <div class="pay-back">
      <el-button text @click="router.push('/profile')">{{ $t('payment.backToProfile') }}</el-button>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import QRCode from 'qrcode'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useI18n } from 'vue-i18n'
import { paymentApi } from '../api/payment'
import { authApi } from '../api/auth'

const { t } = useI18n()
const router = useRouter()

const plans = ref([])
const channels = ref(['wechat'])
const selectedPlan = ref('pro')
const selectedPeriod = ref('')
const selectedChannel = ref('wechat')
const creating = ref(false)
const currentOrder = ref(null)
const qrDataUrl = ref('')
const querying = ref(false)
const paying = ref(false)
const refunding = ref(false)
const notConfigured = ref(false)
const notConfiguredChannel = ref('wechat')
const refunds = ref([])

let pollTimer = null

const selectedPlanPeriods = computed(() => {
  const p = plans.value.find((item) => item.plan === selectedPlan.value)
  return p ? p.periods || [] : []
})

const selectedPeriodDesc = computed(() => {
  const per = selectedPlanPeriods.value.find((item) => item.period === selectedPeriod.value)
  return per ? per.name + ' — ¥' + Number(per.price_yuan).toFixed(2) : ''
})

const scanHint = computed(() => {
  const ch = currentOrder.value?.channel || selectedChannel.value
  return ch === 'alipay' ? t('payment.scanToPayAlipay') : t('payment.scanToPay')
})

const notConfiguredText = computed(() =>
  notConfiguredChannel.value === 'alipay'
    ? t('payment.notConfiguredAlipay')
    : t('payment.notConfigured')
)

const isMock = computed(() =>
  !!(currentOrder.value && currentOrder.value.code_url && currentOrder.value.code_url.includes('MOCK'))
)

const statusText = computed(() => {
  const map = {
    PENDING: t('payment.statusPENDING'),
    PAID: t('payment.statusPAID'),
    CLOSED: t('payment.statusCLOSED'),
  }
  return currentOrder.value ? map[currentOrder.value.status] || t('payment.statusUnknown') : ''
})

const statusTagType = computed(
  () => ({ PENDING: 'warning', PAID: 'success', CLOSED: 'info' })[currentOrder.value?.status] || 'info'
)

function formatTime(value) {
  if (!value) return ''
  return String(value).replace('T', ' ').slice(0, 19)
}

async function loadPlans() {
  try {
    const data = await paymentApi.getPlans()
    plans.value = data.plans || []
    if (Array.isArray(data.channels) && data.channels.length) {
      channels.value = data.channels
      if (!channels.value.includes(selectedChannel.value)) {
        selectedChannel.value = channels.value[0]
      }
    }
    if (plans.value.length) {
      selectedPlan.value = plans.value[0].plan
      const first = selectedPlanPeriods.value[0]
      selectedPeriod.value = first ? first.period : ''
    }
  } catch (e) {
    ElMessage.error(e.message || t('payment.loadOrdersFailed'))
  }
}

async function handleCreate() {
  creating.value = true
  try {
    const data = await paymentApi.createOrder(selectedPlan.value, selectedPeriod.value, '', selectedChannel.value)
    currentOrder.value = data.order
    refunds.value = []
    notConfigured.value = false
    qrDataUrl.value = data.code_url ? await QRCode.toDataURL(data.code_url, { width: 220, margin: 1 }) : ''
    startPolling()
  } catch (e) {
    notConfiguredChannel.value = selectedChannel.value
    notConfigured.value = /未配置|not configured/i.test(e.message || '')
    ElMessage.error(e.message || t('payment.createFailed', { msg: '' }))
  } finally {
    creating.value = false
  }
}

async function handleQuery() {
  if (!currentOrder.value) return
  querying.value = true
  try {
    const data = await paymentApi.queryOrder(currentOrder.value.id)
    currentOrder.value = data.order
    if (currentOrder.value.status === 'PAID') {
      stopPolling()
      await authApi.refreshUser()
      ElMessage.success(t('payment.paySuccess', { plan: currentOrder.value.plan }))
    }
  } catch (e) {
    ElMessage.error(e.message || t('payment.queryFailed', { msg: '' }))
  } finally {
    querying.value = false
  }
}

async function handleMockPay() {
  if (!currentOrder.value) return
  paying.value = true
  try {
    const data = await paymentApi.mockPay(currentOrder.value.id)
    currentOrder.value = data.order
    stopPolling()
    await authApi.refreshUser()
    ElMessage.success(t('payment.paySuccess', { plan: currentOrder.value.plan }))
  } catch (e) {
    ElMessage.error(e.message || t('payment.queryFailed', { msg: '' }))
  } finally {
    paying.value = false
  }
}

async function handleClose() {
  if (!currentOrder.value) return
  try {
    const data = await paymentApi.closeOrder(currentOrder.value.id)
    currentOrder.value = data.order
    stopPolling()
    ElMessage.info(t('payment.closed'))
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function loadRefunds() {
  if (!currentOrder.value) return
  try {
    const data = await paymentApi.listRefunds(currentOrder.value.id)
    refunds.value = data.refunds || []
  } catch (e) {
    /* 退款记录加载失败不影响主流程 */
  }
}

async function handleRefund() {
  if (!currentOrder.value) return
  try {
    await ElMessageBox.confirm(t('payment.refundConfirm'), t('payment.refundTitle'), {
      type: 'warning',
      confirmButtonText: t('payment.refundOrder'),
      cancelButtonText: t('common.cancel'),
    })
  } catch (e) {
    return // 用户取消
  }
  refunding.value = true
  try {
    const data = await paymentApi.refundOrder(currentOrder.value.id, t('payment.refundDefaultReason'))
    currentOrder.value = data.order
    stopPolling()
    await loadRefunds()
    ElMessage.success(t('payment.msgRefunded'))
  } catch (e) {
    ElMessage.error(e.message || t('payment.queryFailed', { msg: '' }))
  } finally {
    refunding.value = false
  }
}

// 用户视角：退款申请受理即视为已退款，款项由渠道在几分钟内原路退回
function refundDisplayStatus(refund) {
  if (!refund) return ''
  if (currentOrder.value?.status === 'REFUNDED' && refund.status === 'PROCESSING') return 'SUCCESS'
  return refund.status
}

function refundStatusText(status) {
  const map = {
    PROCESSING: t('payment.refundStatusPROCESSING'),
    SUCCESS: t('payment.refundStatusSUCCESS'),
    CLOSED: t('payment.refundStatusCLOSED'),
    ABNORMAL: t('payment.refundStatusABNORMAL'),
  }
  return map[status] || status
}

function refundStatusTagType(status) {
  return (
    {
      PROCESSING: 'warning',
      SUCCESS: 'success',
      CLOSED: 'info',
      ABNORMAL: 'danger',
    }[status] || 'info'
  )
}

function startPolling() {
  stopPolling()
  pollTimer = setInterval(async () => {
    if (currentOrder.value && currentOrder.value.status === 'PENDING') {
      await handleQuery()
    } else {
      stopPolling()
    }
  }, 5000)
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

onMounted(loadPlans)
onUnmounted(stopPolling)
</script>

<style scoped>
.payment-page {
  max-width: 900px;
  margin: 0 auto;
}
.pay-plan-group {
  display: flex;
  flex-wrap: wrap;
}
.pay-plan-desc {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  margin-top: 12px;
}
.pay-create-actions {
  margin-top: 16px;
}
.pay-qr-area {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
}
.pay-qr {
  width: 220px;
  height: 220px;
  border: 1px solid var(--el-border-color);
  border-radius: 8px;
}
.pay-status-row {
  min-height: 24px;
}
.pay-amount {
  font-size: 16px;
  font-weight: 600;
}
.pay-meta {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.pay-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 8px;
}
.pay-back {
  margin-top: 16px;
  text-align: center;
}
</style>
