<template>
  <div v-if="resolvedTargetId" class="content-feedback">
    <div class="cf-row">
      <span class="cf-prompt">{{ $t('contentFeedback.prompt') }}</span>

      <el-button
        class="cf-btn"
        size="small"
        text
        :class="reaction === 'up' ? 'active up' : ''"
        @click="handleReaction('up')"
      >
        <el-icon><CaretTop /></el-icon>
        <span>{{ $t('contentFeedback.like') }}</span>
      </el-button>

      <el-button
        class="cf-btn"
        size="small"
        text
        :class="reaction === 'down' ? 'active down' : ''"
        @click="handleReaction('down')"
      >
        <el-icon><CaretBottom /></el-icon>
        <span>{{ $t('contentFeedback.dislike') }}</span>
      </el-button>
    </div>

    <el-input
      v-if="reaction && showInput"
      v-model="feedbackText"
      type="textarea"
      :rows="2"
      maxlength="500"
      show-word-limit
      resize="none"
      class="cf-input"
      :placeholder="$t('contentFeedback.textPlaceholder')"
      @blur="saveText"
      @keyup.enter="saveText"
    />
  </div>
</template>

<script setup>
import { ref, computed, watch, nextTick } from 'vue'
import { ElMessage } from 'element-plus'
import { CaretTop, CaretBottom } from '@element-plus/icons-vue'
import { useI18n } from 'vue-i18n'
import { contentFeedbackApi } from '../api/contentFeedback'

const props = defineProps({
  module: { type: String, required: true },
  targetId: { type: [String, Number], default: '' },
})

const { t } = useI18n()

const reaction = ref('')
const feedbackText = ref('')
const showInput = ref(false)
const submitting = ref(false)
let lastSavedText = ''

const resolvedTargetId = computed(() => {
  const v = props.targetId
  return (v === undefined || v === null || v === '' || v === 0) ? '' : String(v)
})

watch(resolvedTargetId, (val) => {
  if (val) {
    loadState()
  } else {
    reaction.value = ''
    feedbackText.value = ''
    showInput.value = false
  }
}, { immediate: true })

const loadState = async () => {
  try {
    const res = await contentFeedbackApi.get(props.module, resolvedTargetId.value)
    const fb = res && res.feedback
    reaction.value = fb ? fb.reaction : ''
    feedbackText.value = (fb && fb.feedback_text) || ''
    lastSavedText = feedbackText.value.trim()
    showInput.value = !!reaction.value
  } catch (e) {
    reaction.value = ''
    feedbackText.value = ''
    showInput.value = false
  }
}

const handleReaction = async (val) => {
  if (submitting.value || !resolvedTargetId.value) return
  if (reaction.value === val) {
    submitting.value = true
    try {
      await contentFeedbackApi.remove(props.module, resolvedTargetId.value)
      reaction.value = ''
      feedbackText.value = ''
      lastSavedText = ''
      showInput.value = false
      ElMessage.success(t('contentFeedback.msgRemoved'))
    } catch (e) {
      ElMessage.error(t('contentFeedback.msgRemovedFailed'))
    } finally {
      submitting.value = false
    }
    return
  }
  submitting.value = true
  try {
    const res = await contentFeedbackApi.submit(props.module, resolvedTargetId.value, val, feedbackText.value.trim())
    if (res && res.feedback) {
      reaction.value = val
      showInput.value = true
    }
  } catch (e) {
    ElMessage.error(t('contentFeedback.msgFailed'))
    submitting.value = false
    return
  }
  submitting.value = false
  nextTick(() => {
    const box = document.querySelector('.content-feedback textarea')
    if (box) box.focus()
  })
}

const saveText = async () => {
  if (!reaction.value || !resolvedTargetId.value || submitting.value) return
  const text = feedbackText.value.trim()
  if (text === lastSavedText) return
  submitting.value = true
  try {
    const res = await contentFeedbackApi.submit(props.module, resolvedTargetId.value, reaction.value, text)
    if (res && res.feedback) {
      lastSavedText = (res.feedback.feedback_text || '').trim()
    }
  } catch (e) {
    ElMessage.error(t('contentFeedback.msgSaveFailed'))
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.content-feedback {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 10px;
  padding: 8px 10px;
  border-radius: 10px;
  background: #f2f4f8;
  border: 1px solid #e6e9f0;
}

.cf-row {
  display: inline-flex;
  align-items: center;
  gap: 2px;
}

.cf-prompt {
  font-size: 12px;
  color: var(--slate);
  margin-right: 6px;
  white-space: nowrap;
}

.cf-btn {
  padding: 4px 8px;
  color: var(--slate);
  transition: color 0.2s, transform 0.15s;
}

.cf-btn:hover {
  color: var(--sapphire);
  transform: translateY(-1px);
}

.cf-btn.active.up {
  color: #67c23a;
  font-weight: 600;
}

.cf-btn.active.down {
  color: #f56c6c;
  font-weight: 600;
}

.cf-input {
  max-width: 420px;
}
</style>
