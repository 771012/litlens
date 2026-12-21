<template>
  <el-dialog
    :model-value="modelValue"
    :title="$t('llmConfig.title')"
    width="580px"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <el-alert
      :title="$t('llmConfig.storageHint')"
      type="warning"
      :closable="false"
      show-icon
    />

    <el-form label-position="top" class="llm-form">
      <el-form-item :label="$t('llmConfig.preset')">
        <el-select v-model="presetKey" class="llm-full" @change="applyPreset">
          <el-option v-for="p in LLM_PRESETS" :key="p.key" :label="p.label" :value="p.key" />
        </el-select>
      </el-form-item>

      <el-form-item :label="$t('llmConfig.baseUrl')" required>
        <el-input v-model="form.baseUrl" :placeholder="$t('llmConfig.baseUrlPlaceholder')" />
      </el-form-item>

      <el-form-item :label="$t('llmConfig.apiKey')" required>
        <el-input
          v-model="form.apiKey"
          type="password"
          show-password
          :placeholder="$t('llmConfig.apiKeyPlaceholder')"
        />
      </el-form-item>

      <el-form-item :label="$t('llmConfig.model')">
        <el-input v-model="form.model" :placeholder="$t('llmConfig.modelPlaceholder')" />
        <p class="llm-hint">{{ $t('llmConfig.modelHint') }}</p>
      </el-form-item>

      <el-form-item :label="$t('llmConfig.embeddingModel')">
        <el-input
          v-model="form.embeddingModel"
          :placeholder="$t('llmConfig.embeddingModelPlaceholder')"
        />
        <p class="llm-hint">{{ $t('llmConfig.embeddingModelHint') }}</p>
      </el-form-item>
    </el-form>

    <div class="llm-actions">
      <el-button :disabled="!canSubmit" :loading="testing" @click="testConnection">
        {{ testing ? $t('llmConfig.testing') : $t('llmConfig.test') }}
      </el-button>
      <el-button :disabled="!hasSaved" @click="clearAll">{{ $t('llmConfig.clear') }}</el-button>
      <el-button type="primary" :disabled="!canSubmit" @click="save">
        {{ $t('llmConfig.save') }}
      </el-button>
    </div>
  </el-dialog>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { useI18n } from 'vue-i18n'
import { llmApi } from '../api/llm'
import {
  LLM_PRESETS,
  clearLlmConfig,
  getLlmConfig,
  saveLlmConfig,
} from '../composables/useLlmConfig'

const { t } = useI18n()

const props = defineProps({
  modelValue: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue'])

const form = ref({ baseUrl: '', apiKey: '', model: '', embeddingModel: '' })
const presetKey = ref('dashscope')
const testing = ref(false)
const hasSaved = ref(false)

const canSubmit = computed(
  () => !!form.value.baseUrl.trim() && !!form.value.apiKey.trim()
)

const load = () => {
  const saved = getLlmConfig()
  hasSaved.value = saved !== null
  if (saved) {
    form.value = {
      baseUrl: saved.baseUrl,
      apiKey: saved.apiKey,
      model: saved.model || '',
      embeddingModel: saved.embeddingModel || '',
    }
    const matched = LLM_PRESETS.find((p) => p.baseUrl && p.baseUrl === saved.baseUrl)
    presetKey.value = matched ? matched.key : 'custom'
  }
}

const applyPreset = (key) => {
  const preset = LLM_PRESETS.find((p) => p.key === key)
  if (!preset || !preset.baseUrl) return
  form.value.baseUrl = preset.baseUrl
  if (preset.model) form.value.model = preset.model
  form.value.embeddingModel = preset.embeddingModel || ''
}

const save = () => {
  saveLlmConfig(form.value)
  hasSaved.value = true
  ElMessage.success(t('llmConfig.saved'))
  window.dispatchEvent(new CustomEvent('llm:settings-changed'))
}

const clearAll = () => {
  clearLlmConfig()
  form.value = { baseUrl: '', apiKey: '', model: '', embeddingModel: '' }
  presetKey.value = 'custom'
  hasSaved.value = false
  ElMessage.success(t('llmConfig.cleared'))
  window.dispatchEvent(new CustomEvent('llm:settings-changed'))
}

const testConnection = async () => {
  // 先落本地，请求拦截器才会带上新的 X-LLM-* 头
  saveLlmConfig(form.value)
  hasSaved.value = true
  testing.value = true
  try {
    const res = await llmApi.test()
    ElMessage.success(
      t('llmConfig.testOk', { model: res.model || t('llmConfig.modelDefault') })
    )
  } catch (err) {
    ElMessage.error(t('llmConfig.testFail', { msg: err.message }))
  } finally {
    testing.value = false
  }
}

watch(
  () => props.modelValue,
  (val) => {
    if (val) load()
  }
)
</script>

<style scoped>
.llm-form {
  margin-top: 16px;
}

.llm-full {
  width: 100%;
}

.llm-hint {
  margin: 6px 0 0;
  color: var(--slate);
  font-size: 12px;
  line-height: 1.6;
}

.llm-actions {
  margin-top: 18px;
  text-align: right;
}
</style>
