<template>
  <el-dialog
    :model-value="modelValue"
    :title="$t('upgrade.title')"
    width="580px"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div v-if="loading" class="dialog-loading">
      <el-icon class="loading-spin" :size="26"><Loading /></el-icon>
    </div>
    <template v-else>
      <p class="upgrade-dialog-desc">
        {{ $t('upgrade.desc') }}
      </p>
      <el-table :data="upgradeRows" size="small" border>
        <el-table-column prop="label" :label="$t('upgrade.quotaItem')" min-width="150" />
        <el-table-column prop="free" :label="$t('upgrade.free')" width="110" align="center" />
        <el-table-column prop="pro" :label="$t('upgrade.pro')" width="110" align="center" />
      </el-table>
      <div v-if="myRequest" class="upgrade-request-status">
        {{ $t('upgrade.currentRequest') }}<el-tag :type="requestTagType">{{ requestStatusText }}</el-tag>
        <span class="upgrade-request-time">{{ formatDate(myRequest.created_at) }}</span>
      </div>
      <!-- 在线支付已开放：跳转扫码支付页 -->
      <div v-if="paymentEnabled" class="upgrade-dialog-pay">
        <el-alert
          :title="$t('payment.entryHint')"
          type="success"
          :closable="false"
          show-icon
        />
        <el-button type="success" style="margin-top: 12px" @click="goPay">
          {{ $t('payment.goPay') }}
        </el-button>
      </div>
      <!-- 在线支付未开放（商户号未下来）：改走人工开通，不产生僵尸订单 -->
      <div v-else class="upgrade-manual-open">
        <el-alert
          :title="$t('payment.manualOpenTitle')"
          type="info"
          :closable="false"
          show-icon
        />
        <p class="upgrade-manual-desc">{{ $t('payment.manualOpenDesc') }}</p>
        <div v-if="contactWechat" class="upgrade-manual-id">
          <span class="upgrade-manual-label">{{ $t('payment.manualOpenWechat') }}：</span>
          <el-tag type="success" size="large">{{ contactWechat }}</el-tag>
          <el-button size="small" @click="copyWechat">{{ $t('payment.manualOpenCopy') }}</el-button>
        </div>
        <img
          v-if="contactQr"
          :src="contactQr"
          class="upgrade-manual-qr"
          :alt="$t('payment.manualOpenQrAlt')"
        />
        <p v-if="!contactWechat && !contactQr" class="upgrade-manual-fallback">
          {{ $t('payment.manualOpenNoContact') }}
        </p>
      </div>
      <div class="upgrade-dialog-actions">
        <el-button
          type="primary"
          :loading="submitting"
          :disabled="!!myRequest && myRequest.status === 'pending'"
          @click="submit('pro')"
        >
          {{ $t('upgrade.applyPro') }}
        </el-button>
        <el-button
          :loading="submitting"
          :disabled="!!myRequest && myRequest.status === 'pending'"
          @click="submit('enterprise')"
        >
          {{ $t('upgrade.applyEnterprise') }}
        </el-button>
      </div>
    </template>
  </el-dialog>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { authApi } from '../api/auth'
import { paymentApi } from '../api/payment'
import { useI18n } from 'vue-i18n'
import { getLocale } from '../i18n'

const { t } = useI18n()
const router = useRouter()

const props = defineProps({
  modelValue: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue'])

const loading = ref(false)
const submitting = ref(false)
const usageData = ref({})
const myRequest = ref(null)
// 在线支付是否开放；未开放时改为人工开通（见后端 PAYMENT_ENABLED）
const paymentEnabled = ref(true)
const contactWechat = ref('')
const contactQr = ref('')

const formatLimit = (limit) => {
  if (limit === undefined || limit === null) return '-'
  if (limit >= 999999) return t('upgrade.unlimited')
  return String(limit)
}

const upgradeRows = computed(() => {
  const al = usageData.value?.all_limits || {}
  const free = al.free || {}
  const pro = al.pro || {}
  const raw = [
    { label: t('upgrade.rowPapers'), free: free.papers, pro: pro.papers },
    { label: t('upgrade.rowSessions'), free: free.chat_sessions, pro: pro.chat_sessions },
    { label: t('upgrade.rowDailyExtraction'), free: free.extractions_per_day, pro: pro.extractions_per_day },
    { label: t('upgrade.rowDailyComparison'), free: free.comparisons_per_day, pro: pro.comparisons_per_day },
    { label: t('upgrade.rowDailyChat'), free: free.chat_messages_per_day, pro: pro.chat_messages_per_day },
    { label: t('upgrade.rowPapersPerComparison'), free: free.papers_per_comparison, pro: pro.papers_per_comparison },
    { label: t('upgrade.rowPapersPerChat'), free: free.papers_per_chat, pro: pro.papers_per_chat },
    { label: t('upgrade.rowMaxFileSize'), free: free.max_file_size_mb, pro: pro.max_file_size_mb },
    { label: t('upgrade.rowMaxPages'), free: free.max_pages_per_paper, pro: pro.max_pages_per_paper },
    { label: t('upgrade.rowCustomTemplates'), free: free.custom_templates, pro: pro.custom_templates },
  ]
  return raw.map((r) => ({
    label: r.label,
    free: r.free === undefined ? '-' : formatLimit(r.free),
    pro: r.pro === undefined ? '-' : formatLimit(r.pro),
  }))
})

const requestStatusText = computed(() => {
  if (!myRequest.value) return ''
  const map = { pending: t('upgrade.statusPending'), approved: t('upgrade.statusApproved'), rejected: t('upgrade.statusRejected') }
  return map[myRequest.value.status] || myRequest.value.status
})

const requestTagType = computed(() => {
  if (!myRequest.value) return 'info'
  const map = { pending: 'warning', approved: 'success', rejected: 'danger' }
  return map[myRequest.value.status] || 'info'
})

const loadData = async () => {
  loading.value = true
  try {
    const [usage, request, plans] = await Promise.all([
      authApi.getUsage(),
      authApi.getUpgradeRequest(),
      // 只读接口；失败不影响升级申请主流程
      paymentApi.getPlans().catch(() => null),
    ])
    usageData.value = usage
    myRequest.value = request.request || null
    // 拿不到开关状态时按「未开放」处理：宁可让用户看到人工开通入口，
    // 也不要弹出一个点了就 503 的支付按钮。
    // （后端字段缺失时 enabled !== false 仍为 true，兼容旧版本）
    paymentEnabled.value = plans ? plans.enabled !== false : false
    contactWechat.value = (plans && plans.contact && plans.contact.wechat_id) || ''
    contactQr.value = (plans && plans.contact && plans.contact.qr_image) || ''
  } catch (e) {
    ElMessage.error(t('upgrade.msgLoadFailed'))
  } finally {
    loading.value = false
  }
}

const submit = async (plan) => {
  submitting.value = true
  try {
    const result = await authApi.upgradeRequest(plan)
    myRequest.value = result.request
    ElMessage.success(t('upgrade.msgSubmitted'))
  } catch (error) {
    ElMessage.error(t('upgrade.msgSubmitFailed', { msg: error.message }))
  } finally {
    submitting.value = false
  }
}

const goPay = () => {
  emit('update:modelValue', false)
  router.push('/payment')
}

const copyWechat = async () => {
  if (!contactWechat.value) return
  try {
    await navigator.clipboard.writeText(contactWechat.value)
    ElMessage.success(t('payment.manualOpenCopied'))
  } catch (e) {
    // 非 HTTPS 或浏览器不支持剪贴板 API 时退化为直接展示
    ElMessage.info(contactWechat.value)
  }
}

const formatDate = (dateStr) => {
  if (!dateStr) return '-'
  try {
    return new Date(dateStr).toLocaleDateString(getLocale() === 'zh' ? 'zh-CN' : 'en-US')
  } catch (e) {
    return dateStr
  }
}

watch(() => props.modelValue, (val) => {
  if (val) {
    loadData()
  }
})
</script>

<style scoped>
.dialog-loading {
  text-align: center;
  padding: 24px;
}

.loading-spin {
  animation: spin 1s linear infinite;
  color: var(--sapphire);
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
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

.upgrade-manual-open {
  margin-top: 16px;
}

.upgrade-manual-desc {
  margin: 10px 0 0;
  color: var(--slate);
  font-size: 13px;
  line-height: 1.7;
}

.upgrade-manual-id {
  margin-top: 12px;
  display: flex;
  align-items: center;
  gap: 10px;
}

.upgrade-manual-label {
  color: var(--slate);
  font-size: 13px;
}

.upgrade-manual-qr {
  margin-top: 12px;
  width: 160px;
  height: 160px;
  border-radius: 8px;
  border: 1px solid #e4e7ed;
}

.upgrade-manual-fallback {
  margin: 10px 0 0;
  color: var(--mist);
  font-size: 12px;
}
</style>
