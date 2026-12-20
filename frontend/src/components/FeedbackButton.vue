<template>
  <div class="feedback-wrapper">
    <el-button
      class="feedback-button"
      circle
      :icon="ChatLineSquare"
      @click="showDialog = true"
    />

    <el-dialog
      v-model="showDialog"
      :title="$t('feedback.title')"
      width="500px"
      :close-on-click-modal="false"
    >
      <div class="feedback-content">
        <p class="feedback-hint">
          {{ $t('feedback.hint') }}
        </p>
        
        <el-form label-position="top">
          <el-form-item :label="$t('feedback.type')">
            <el-select v-model="feedbackType" :placeholder="$t('feedback.selectPlaceholder')">
              <el-option :label="$t('feedback.typeFeature')" value="feature" />
              <el-option :label="$t('feedback.typeBug')" value="bug" />
              <el-option :label="$t('feedback.typeQuestion')" value="question" />
              <el-option :label="$t('feedback.typeOther')" value="other" />
            </el-select>
          </el-form-item>

          <el-form-item :label="$t('feedback.detail')">
            <el-input
              v-model="feedbackText"
              type="textarea"
              :rows="5"
              :placeholder="$t('feedback.detailPlaceholder')"
              maxlength="500"
              show-word-limit
            />
          </el-form-item>
        </el-form>

        <div v-if="QQ_GROUP_ENABLED" class="qq-group-section">
          <div class="qq-group-divider">
            <span class="divider-text">{{ $t('feedback.qqDivider') }}</span>
          </div>
          
          <div class="qq-group-content">
            <div class="qq-group-info">
              <div class="qq-group-number">
                <span class="qq-label">{{ $t('feedback.qqLabel') }}</span>
                <span class="qq-number">123456789</span>
                <el-button 
                  size="small" 
                  text 
                  @click="copyQQNumber"
                  class="copy-btn"
                >
                  <el-icon><DocumentCopy /></el-icon>
                </el-button>
              </div>
              <p class="qq-hint">{{ $t('feedback.qqHint') }}</p>
            </div>
            
            <div class="qq-group-qrcode">
              <div class="qrcode-placeholder">
                <el-icon :size="48" color="#C8C5BF"><Picture /></el-icon>
                <span class="placeholder-text">{{ $t('feedback.qrcodePlaceholder') }}</span>
              </div>
            </div>
          </div>
        </div>
      </div>

      <template #footer>
        <div class="dialog-footer">
          <el-button @click="showDialog = false">{{ $t('common.cancel') }}</el-button>
          <el-button type="primary" @click="submitFeedback" :disabled="!feedbackText.trim()" :loading="submitting">
            {{ $t('feedback.submit') }}
          </el-button>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { ChatLineSquare, DocumentCopy, Picture } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const showDialog = ref(false)
const feedbackType = ref('feature')
const feedbackText = ref('')

const QQ_GROUP_ENABLED = false

const submitting = ref(false)

const submitFeedback = async () => {
  submitting.value = true
  try {
    const res = await fetch('/api/feedback/submit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        type: feedbackType.value,
        text: feedbackText.value,
      }),
    })
    const data = await res.json()
    if (!res.ok) {
      ElMessage.error(data.detail || t('feedback.msgSendFailed'))
      return
    }
    ElMessage.success(data.message || t('feedback.msgSubmitted'))
    showDialog.value = false
    feedbackText.value = ''
    feedbackType.value = 'feature'
  } catch (e) {
    ElMessage.error(t('feedback.msgNetworkError'))
  } finally {
    submitting.value = false
  }
}

const copyQQNumber = async () => {
  try {
    await navigator.clipboard.writeText('123456789')
    ElMessage.success(t('feedback.msgCopied'))
  } catch (e) {
    ElMessage.error(t('feedback.msgCopyFailed'))
  }
}
</script>

<style scoped>
.feedback-wrapper {
  position: fixed;
  top: 24px;
  right: 24px;
  z-index: 1000;
}

.feedback-button {
  width: 48px;
  height: 48px;
  box-shadow: 0 4px 12px rgba(26, 28, 36, 0.15);
  background: var(--sapphire);
  color: white;
  border: none;
  transition: all 0.2s ease;
}

.feedback-button:hover {
  background: var(--sapphire-light);
  transform: scale(1.05);
  box-shadow: 0 6px 16px rgba(26, 28, 36, 0.2);
}

.feedback-content {
  padding: 0 4px;
}

.feedback-hint {
  color: var(--slate);
  font-size: 14px;
  margin: 0 0 20px 0;
  line-height: 1.6;
}

.dialog-footer {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
}

:deep(.el-dialog__header) {
  border-bottom: 1px solid var(--mist);
  padding-bottom: 16px;
}

:deep(.el-dialog__title) {
  font-family: 'Noto Serif SC', serif;
  font-weight: 600;
  color: var(--ink);
}

:deep(.el-form-item__label) {
  font-weight: 500;
  color: var(--graphite);
}

/* QQ Group Section */
.qq-group-section {
  margin-top: 8px;
}

.qq-group-divider {
  display: flex;
  align-items: center;
  margin: 24px 0 20px;
}

.qq-group-divider::before,
.qq-group-divider::after {
  content: '';
  flex: 1;
  height: 1px;
  background: var(--mist);
}

.divider-text {
  padding: 0 16px;
  font-size: 13px;
  color: var(--slate);
  white-space: nowrap;
}

.qq-group-content {
  display: flex;
  gap: 24px;
  align-items: flex-start;
}

.qq-group-info {
  flex: 1;
}

.qq-group-number {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.qq-label {
  font-size: 14px;
  color: var(--graphite);
  font-weight: 500;
}

.qq-number {
  font-size: 16px;
  font-weight: 600;
  color: var(--sapphire);
  font-family: 'JetBrains Mono', monospace;
  letter-spacing: 0.5px;
}

.copy-btn {
  padding: 4px;
  color: var(--slate);
  transition: color 0.2s;
}

.copy-btn:hover {
  color: var(--sapphire);
}

.qq-hint {
  font-size: 12px;
  color: var(--slate);
  margin: 0;
  line-height: 1.5;
}

.qq-group-qrcode {
  flex-shrink: 0;
}

.qrcode-placeholder {
  width: 120px;
  height: 120px;
  border: 2px dashed var(--mist);
  border-radius: 8px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  background: var(--warm-bg);
}

.placeholder-text {
  font-size: 12px;
  color: var(--slate);
}
</style>
