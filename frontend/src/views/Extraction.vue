<template>
  <div class="extraction-page">
    <div class="page-header">
      <div class="page-header-bar"></div>
      <h2>{{ $t('extraction.title') }}</h2>
    </div>
    <p class="desc">{{ $t('extraction.desc') }}</p>

    <!-- Loading overlay -->
    <el-dialog
      v-model="extracting"
      :title="$t('extraction.extractingTitle')"
      :close-on-click-modal="false"
      :close-on-press-escape="false"
      :show-close="false"
      width="400px"
      align-center
    >
      <div style="text-align: center; padding: 20px">
        <el-progress :percentage="extractProgress" :stroke-width="12" />
        <p style="margin-top: 16px; color: var(--graphite)">{{ extractStatus }}</p>
        <p style="margin-top: 8px; color: var(--slate); font-size: 12px">
          {{ $t('extraction.waitHint') }}
        </p>
      </div>
    </el-dialog>

    <el-row :gutter="20">
      <el-col :span="8">
        <el-card>
          <template #header>{{ $t('extraction.selectPaper') }}</template>
          <el-select
            v-model="selectedPaperId"
            :placeholder="$t('extraction.paperPlaceholder')"
            filterable
            style="width: 100%"
            @change="loadExtraction"
          >
            <el-option
              v-for="paper in papers"
              :key="paper.id"
              :label="paper.title"
              :value="paper.id"
            />
          </el-select>

          <div style="margin-top: 16px">
            <div style="font-size: 12px; color: #606266; margin-bottom: 6px">{{ $t('extraction.templateLabel') }}</div>
            <el-select v-model="selectedTemplateId" :placeholder="$t('extraction.templatePlaceholder')" filterable style="width: 100%">
              <el-option
                v-for="tpl in templates"
                :key="tpl.id"
                :label="tpl.name + (tpl.is_system ? ' (' + $t('extraction.templateSystem') + ')' : '')"
                :value="tpl.id"
              />
            </el-select>
            <div style="display: flex; gap: 8px; margin-top: 8px">
              <el-button size="small" @click="openTemplateManager(null)" :disabled="!canCreateTemplate">
                {{ $t('extraction.newTemplate') }}
              </el-button>
              <el-button v-if="selectedTemplateId && !isSystemTemplate(selectedTemplateId)" size="small" @click="openTemplateManager(selectedTemplateId)">
                {{ $t('common.edit') }}
              </el-button>
              <el-button v-if="selectedTemplateId && !isSystemTemplate(selectedTemplateId)" size="small" type="danger" plain @click="deleteTemplate(selectedTemplateId)">
                {{ $t('common.delete') }}
              </el-button>
            </div>
            <!-- 模板显示：直接展示所选模板的结构 -->
            <div v-if="loadingTemplateDetail" style="margin-top: 8px; font-size: 12px; color: #909399">
              {{ $t('extraction.loadingTemplate') }}
            </div>
            <div v-else-if="selectedTemplateDetail" class="template-preview">
              <div class="template-preview-head">
                <strong class="template-preview-name">{{ selectedTemplateDetail.name }}</strong>
                <el-tag size="small" :type="selectedTemplateDetail.is_system ? 'info' : 'success'" effect="plain">
                  {{ selectedTemplateDetail.is_system ? $t('extraction.templateSystem') : $t('extraction.templateCustom') }}
                </el-tag>
              </div>
              <div v-if="selectedTemplateDetail.description" class="template-preview-desc">
                {{ selectedTemplateDetail.description }}
              </div>
              <div v-for="cat in selectedTemplateDetail.categories" :key="cat.id" class="template-preview-cat">
                <div class="template-preview-cat-name">{{ cat.name }}</div>
                <div v-if="cat.fields.length" class="template-preview-fields">
                  <div v-for="f in cat.fields" :key="f.id" class="template-preview-field">
                    <span class="tpl-field-name">{{ f.name }}</span>
                    <span v-if="f.description" class="tpl-field-desc">{{ f.description }}</span>
                  </div>
                </div>
                <div v-else class="template-preview-empty">{{ $t('extraction.noFields') }}</div>
              </div>
            </div>
            <div v-if="!canCreateTemplate" style="margin-top: 8px; font-size: 12px; color: #e6a23c">
              {{ $t('extraction.proTemplateHint') }}
            </div>
          </div>

          <el-button
            type="primary"
            @click="runExtraction"
            :disabled="!selectedPaperId || extracting"
            style="width: 100%; margin-top: 16px"
          >
            {{ extractionData ? $t('extraction.reextract') : $t('extraction.runExtract') }}
          </el-button>

          <el-tag v-if="extractionData" type="success" style="margin-top: 12px">
            {{ $t('extraction.hasResult') }}
          </el-tag>
        </el-card>
      </el-col>

      <el-col :span="16">
        <div v-if="loadingExtraction" class="placeholder">
          <el-icon class="is-loading" :size="32"><Loading /></el-icon>
          <p>{{ $t('extraction.loadingResult') }}</p>
        </div>

        <div v-else-if="!extractionData && !extracting" class="placeholder">
          <el-empty :description="$t('extraction.chooseAndRun')" />
        </div>

        <div v-else-if="extractionData">
          <el-tag v-if="extractionData.ai_generated !== false" size="small" type="info" effect="plain" class="ai-badge-tag" style="margin-bottom: 12px">{{ $t('common.aiGenerated') }}</el-tag>
          <el-alert
            v-if="extractionData.parse_error"
            :title="$t('extraction.parseErrorTitle')"
            type="warning"
            show-icon
            style="margin-bottom: 16px"
          />

          <el-collapse v-model="activeSections">
            <el-collapse-item
              v-for="sec in resultSections"
              :key="sec.name"
              :title="sectionLabel(sec.name)"
              :name="sec.name"
            >
              <div v-if="sec.keys.length">
                <div v-for="key in sec.keys" :key="key" class="field-item">
                  <strong>
                    {{ fieldLabel(sec.name, key) }}
                    <el-tag v-if="isEdited(sec.name, key)" size="small" type="info" effect="plain" class="edited-tag">{{ $t('extraction.edited') }}</el-tag>
                  </strong>

                  <template v-if="editingField === sec.name + '.' + key">
                    <el-input
                      v-model="editDraft"
                      type="textarea"
                      :rows="3"
                      :placeholder="$t('extraction.enterField', { field: fieldLabel(sec.name, key) })"
                    />
                    <div class="edit-actions">
                      <el-button size="small" type="primary" @click="saveEdit(sec.name, key)">{{ $t('common.save') }}</el-button>
                      <el-button size="small" @click="cancelEdit">{{ $t('common.cancel') }}</el-button>
                    </div>
                  </template>

                  <template v-else>
                    <el-tag v-if="isBlankValue(displayValue(sec.name, key))" size="small" type="info" effect="plain">{{ $t('extraction.recognitionFailed') }}</el-tag>
                    <el-tag v-else-if="isNotMentioned(displayValue(sec.name, key))" size="small" type="info" effect="plain">{{ $t('extraction.notMentioned') }}</el-tag>
                    <p v-else class="field-value">{{ displayValue(sec.name, key) }}</p>
                    <el-button size="small" plain class="field-edit-btn" @click="startEdit(sec.name, key)">
                      {{ isEdited(sec.name, key) ? $t('extraction.modify') : $t('common.edit') }}
                    </el-button>
                    <el-button v-if="isEdited(sec.name, key)" size="small" plain class="field-edit-btn" @click="revertField(sec.name, key)">
                      {{ $t('extraction.revert') }}
                    </el-button>
                  </template>
                </div>
              </div>
              <el-empty v-else :description="$t('extraction.notMentioned')" :image-size="40" />
            </el-collapse-item>
          </el-collapse>

          <el-divider />
          <el-space>
            <el-button @click="copyJson">{{ $t('extraction.copyJson') }}</el-button>
            <el-button @click="downloadJson">{{ $t('extraction.downloadJson') }}</el-button>
            <ContentFeedback
              v-if="selectedPaperId && extractionData"
              module="extraction"
              :target-id="selectedPaperId"
            />
          </el-space>
        </div>
      </el-col>
    </el-row>
  </div>
  <TemplateManager
    v-model="templateManagerVisible"
    :template-id="editingTemplateId"
    :max-categories="maxCategories"
    :max-fields-per-category="maxFieldsPerCategory"
    @saved="onTemplateSaved"
  />
</template>

<script setup>
import { ref, computed, watch, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { libraryApi } from '../api/library'
import { authApi } from '../api/auth'
import TemplateManager from '../components/TemplateManager.vue'
import { extractionApi } from '../api/extraction'
import ContentFeedback from '../components/ContentFeedback.vue'
import { useQuota } from '../composables/useQuota'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const FIELD_LABELS = {
  '基础信息': {
    title: 'extraction.fieldTitle',
    authors: 'extraction.fieldAuthors',
    year: 'extraction.fieldYear',
    task_direction: 'extraction.fieldTaskDirection',
  },
  '核心技术': {
    model_architecture: 'extraction.fieldModelArchitecture',
    algorithm_idea: 'extraction.fieldAlgorithmIdea',
    improvement: 'extraction.fieldImprovement',
  },
  '实验配置': {
    datasets: 'extraction.fieldDatasets',
    experiment_env: 'extraction.fieldExperimentEnv',
    metrics: 'extraction.fieldMetrics',
  },
  '对比基准': {
    baselines: 'extraction.fieldBaselines',
    comparison_models: 'extraction.fieldComparisonModels',
    ablation_conclusion: 'extraction.fieldAblationConclusion',
  },
  '论文短板': {
    limitations: 'extraction.fieldLimitations',
    unsolved_problems: 'extraction.fieldUnsolvedProblems',
    optimization_direction: 'extraction.fieldOptimizationDirection',
  },
}

const templates = ref([])
const selectedTemplateId = ref(null)
const templateManagerVisible = ref(false)
const editingTemplateId = ref(null)
const userPlan = ref('free')
const limits = ref({
  custom_templates: 0,
  max_categories_per_template: 5,
  max_fields_per_category: 5,
})

const canCreateTemplate = computed(() => {
  return userPlan.value === 'pro' || userPlan.value === 'enterprise'
})

const maxCategories = computed(() => limits.value.max_categories_per_template || 5)
const maxFieldsPerCategory = computed(() => limits.value.max_fields_per_category || 5)

const isSystemTemplate = (id) => {
  const tpl = templates.value.find(t => t.id === id)
  return tpl?.is_system
}

const loadTemplates = async () => {
  try {
    const res = await extractionApi.listTemplates()
    templates.value = res.templates || []
    if (templates.value.length > 0 && !selectedTemplateId.value) {
      selectedTemplateId.value = templates.value[0].id
    }
  } catch (e) {
    console.error('Failed to load templates:', e)
  }
}

const { usage: quotaUsage, plan: quotaPlan, limits: quotaLimits, loadUsage, isExhausted, isNear } = useQuota()

const loadUserLimits = async () => {
  try {
    await loadUsage()
    userPlan.value = quotaPlan.value || 'free'
    limits.value = quotaLimits.value || limits.value
  } catch (e) {
    console.error('Failed to load user limits:', e)
  }
}

const openTemplateManager = (templateId) => {
  editingTemplateId.value = templateId
  templateManagerVisible.value = true
}

const onTemplateSaved = async () => {
  await loadTemplates()
}

const deleteTemplate = async (templateId) => {
  const tpl = templates.value.find(t => t.id === templateId)
  try {
    await ElMessageBox.confirm(
      t('extraction.confirmDeleteTemplate', { name: tpl ? tpl.name : '' }),
      t('extraction.deleteTemplateTitle'),
      { type: 'warning', confirmButtonText: t('common.delete'), cancelButtonText: t('common.cancel') }
    )
  } catch (e) {
    return
  }
  try {
    await extractionApi.deleteTemplate(templateId)
    ElMessage.success(t('extraction.templateDeleted'))
    if (selectedTemplateId.value === templateId) {
      selectedTemplateId.value = null
    }
    await loadTemplates()
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || t('extraction.deleteFailed'))
  }
}

// 选中模板后直接加载并显示其结构（分类与字段）
const selectedTemplateDetail = ref(null)
const loadingTemplateDetail = ref(false)

watch(selectedTemplateId, async (id) => {
  if (!id) {
    selectedTemplateDetail.value = null
    return
  }
  loadingTemplateDetail.value = true
  try {
    const res = await extractionApi.getTemplate(id)
    selectedTemplateDetail.value = res.template
  } catch (e) {
    console.error('Failed to load template detail:', e)
    selectedTemplateDetail.value = null
  } finally {
    loadingTemplateDetail.value = false
  }
}, { immediate: true })

const papers = ref([])
const selectedPaperId = ref('')
const extractionData = ref(null)
const edits = ref({})
const editingField = ref('')
const editDraft = ref('')
const extracting = ref(false)
const loadingExtraction = ref(false)
const extractProgress = ref(0)
const extractStatus = ref('')
const activeSections = ref(Object.keys(FIELD_LABELS))

// 结果按实际返回的分类/字段动态渲染，兼容自定义模板
const resultSections = computed(() => {
  const data = extractionData.value
  if (!data || typeof data !== 'object') return []
  return Object.keys(data)
    .filter(section => data[section] && typeof data[section] === 'object' && !Array.isArray(data[section]))
    .map(section => ({ name: section, keys: Object.keys(data[section]) }))
})

const SECTION_LABEL_KEYS = {
  '基础信息': 'extraction.sectionBasic',
  '核心技术': 'extraction.sectionCore',
  '实验配置': 'extraction.sectionExperiment',
  '对比基准': 'extraction.sectionBaselines',
  '论文短板': 'extraction.sectionLimitations',
}

const sectionLabel = (section) => t(SECTION_LABEL_KEYS[section] || section)

const fieldLabel = (section, key) => {
  const k = FIELD_LABELS[section] && FIELD_LABELS[section][key]
  return k ? t(k) : key
}

const syncActiveSections = () => {
  const names = resultSections.value.map(s => s.name)
  if (names.length) activeSections.value = names
}
const route = useRoute()

let progressTimer = null

const startProgress = () => {
  extractProgress.value = 5
  extractStatus.value = t('extraction.statusParsing')
  progressTimer = setInterval(function() {
    if (extractProgress.value < 30) {
      extractProgress.value += 3
      extractStatus.value = t('extraction.statusParsing')
    } else if (extractProgress.value < 70) {
      extractProgress.value += 2
      extractStatus.value = t('extraction.statusCallingLLM')
    } else if (extractProgress.value < 90) {
      extractProgress.value += 1
      extractStatus.value = t('extraction.statusMerging')
    }
  }, 3000)
}

const stopProgress = (success) => {
  if (progressTimer) {
    clearInterval(progressTimer)
    progressTimer = null
  }
  if (success) {
    extractProgress.value = 100
    extractStatus.value = t('extraction.statusDone')
  }
}

const loadPapers = async () => {
  try {
    const result = await libraryApi.listPapers()
    papers.value = result.papers || []
  } catch (error) {
    ElMessage.error(t('extraction.loadFailed', { msg: error.message }))
    papers.value = []
  }
}

const loadExtraction = async () => {
  if (!selectedPaperId.value) {
    extractionData.value = null
    return
  }
  loadingExtraction.value = true
  try {
    const result = await extractionApi.getResult(selectedPaperId.value)
    extractionData.value = result.extracted ? result.data : null
    edits.value = (result.edits && typeof result.edits === 'object') ? result.edits : {}
    syncActiveSections()
  } catch (error) {
    console.error('Load extraction error:', error)
    extractionData.value = null
  } finally {
    loadingExtraction.value = false
  }
}

const runExtraction = async () => {
  if (!selectedPaperId.value) return
  if (isExhausted('extractions_per_day')) {
    ElMessage.error(t('extraction.dailyLimit'))
    return
  }
  if (isNear('extractions_per_day')) {
    ElMessage.warning(t('extraction.dailyNear'))
  }
  extracting.value = true
  startProgress()
  try {
    const result = await extractionApi.extract(selectedPaperId.value, selectedTemplateId.value)
    if (result && result.data) {
      extractionData.value = result.data
      syncActiveSections()
      stopProgress(true)
      setTimeout(function() { extracting.value = false }, 1000)
      ElMessage.success(t('extraction.extractDone'))
    } else {
      throw new Error(t('extraction.emptyResult'))
    }
  } catch (error) {
    stopProgress(false)
    extracting.value = false
    ElMessage.error(t('extraction.extractFailed', { msg: error.message }))
  }
}

const copyJson = () => {
  navigator.clipboard.writeText(JSON.stringify(extractionData.value, null, 2))
  ElMessage.success(t('extraction.copied'))
}

const downloadJson = () => {
  var blob = new Blob([JSON.stringify(extractionData.value, null, 2)], {
    type: 'application/json',
  })
  var url = URL.createObjectURL(blob)
  var a = document.createElement('a')
  a.href = url
  var paper = papers.value.find(function(p) { return p.id === selectedPaperId.value })
  a.download = (paper ? paper.title : 'extraction') + '.json'
  a.click()
  URL.revokeObjectURL(url)
}

const isEdited = (section, key) =>
  edits.value[section] && edits.value[section][key] !== undefined

const displayValue = (section, key) => {
  if (isEdited(section, key)) return edits.value[section][key]
  const base = extractionData.value && extractionData.value[section]
  return base ? (base[key] ?? '') : ''
}

// 抽取占位值：兼容历史英文模式落库的 "Not mentioned"
const NOT_MENTIONED_VALUES = ['未提及', 'Not mentioned']
const isBlankValue = (v) => v == null || String(v).trim() === ''
const isNotMentioned = (v) => NOT_MENTIONED_VALUES.includes(String(v).trim())

const startEdit = (section, key) => {
  editingField.value = section + '.' + key
  const v = displayValue(section, key)
  editDraft.value = (isBlankValue(v) || isNotMentioned(v)) ? '' : v
}

const cancelEdit = () => {
  editingField.value = ''
  editDraft.value = ''
}

const buildMerged = (section, key, value) => {
  const merged = JSON.parse(JSON.stringify(edits.value))
  if (!merged[section]) merged[section] = {}
  merged[section][key] = value
  return merged
}

const saveEdit = async (section, key) => {
  try {
    const merged = buildMerged(section, key, editDraft.value)
    const result = await extractionApi.saveEdit(selectedPaperId.value, merged)
    edits.value = (result.edits && typeof result.edits === 'object') ? result.edits : merged
    editingField.value = ''
    editDraft.value = ''
    ElMessage.success(t('extraction.saved'))
  } catch (error) {
    ElMessage.error(t('extraction.saveFailed', { msg: error.message }))
  }
}

const revertField = async (section, key) => {
  try {
    const merged = JSON.parse(JSON.stringify(edits.value))
    if (merged[section]) delete merged[section][key]
    const result = await extractionApi.saveEdit(selectedPaperId.value, merged)
    edits.value = (result.edits && typeof result.edits === 'object') ? result.edits : merged
    ElMessage.success(t('extraction.reverted'))
  } catch (error) {
    ElMessage.error(t('extraction.saveFailed', { msg: error.message }))
  }
}

onMounted(async () => {
  await loadPapers()
    loadTemplates()
    loadUserLimits()
  const paperId = route.query.paper
  if (paperId && papers.value.some(function (p) { return p.id === paperId })) {
    selectedPaperId.value = paperId
    loadExtraction()
  }
})
</script>

<style scoped>
.extraction-page {
  max-width: 1200px;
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

.desc {
  color: var(--slate);
  font-size: 13px;
  margin-bottom: 24px;
}

.placeholder {
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  min-height: 300px;
  gap: 12px;
  color: var(--slate);
}

/* ── Collapse 美化 ── */
:deep(.el-collapse) {
  border: none;
  border-radius: 10px;
  overflow: hidden;
}

:deep(.el-collapse-item) {
  margin-bottom: 10px;
  border: none !important;
  border-radius: 10px;
  overflow: hidden;
  background: #fff;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05);
  transition: box-shadow 0.2s;
}

:deep(.el-collapse-item:hover) {
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.08);
}

:deep(.el-collapse-item__header) {
  background: #fafafa;
  border: none;
  padding: 0 18px;
  height: 48px;
  font-size: 14px;
  font-weight: 600;
  color: var(--ink);
}

:deep(.el-collapse-item__wrap) {
  border: none;
  padding: 12px 18px 16px;
}

:deep(.el-collapse-item__content) {
  padding-bottom: 0;
}

/* ── 字段项美化 ── */
.field-item {
  margin-bottom: 12px;
  padding: 12px 14px;
  border-radius: 8px;
  border-left: 3px solid #ddd;
  background: linear-gradient(to right, #fafafa 0%, #fff 100%);
  transition: all 0.2s;
}

.field-item:hover {
  background: linear-gradient(to right, #f5f5f5 0%, #fafafa 100%);
  transform: translateX(2px);
}

.field-item:last-child {
  margin-bottom: 0;
}

.field-item strong {
  display: block;
  font-size: 12px;
  font-weight: 600;
  color: var(--slate);
  margin-bottom: 6px;
  text-transform: uppercase;
  letter-spacing: 0.3px;
}

.field-item p {
  margin: 0;
  font-size: 14px;
  line-height: 1.6;
  color: var(--graphite);
  word-break: break-word;
}

.field-value { margin: 0; font-size: 14px; line-height: 1.6; color: var(--graphite); word-break: break-word; }
.edited-tag { margin-left: 6px; }
.edit-actions { margin-top: 8px; display: flex; gap: 8px; }
.field-edit-btn { margin-top: 8px; }

/* 模板显示 */
.template-preview {
  margin-top: 8px;
  border: 1px solid var(--mist);
  border-radius: 6px;
  padding: 10px 12px;
  background: #fff;
  max-height: 320px;
  overflow-y: auto;
}
.template-preview-head {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 6px;
}
.template-preview-name {
  font-size: 13px;
  color: var(--ink);
}
.template-preview-desc {
  font-size: 12px;
  color: var(--slate);
  line-height: 1.5;
  margin-bottom: 8px;
  word-break: break-word;
}
.template-preview-cat {
  margin-bottom: 10px;
}
.template-preview-cat-name {
  font-size: 12px;
  font-weight: 600;
  color: var(--sapphire);
  margin-bottom: 4px;
}
.template-preview-fields {
  padding-left: 8px;
  border-left: 2px solid var(--cream);
}
.template-preview-field {
  display: flex;
  flex-direction: column;
  padding: 3px 0;
}
.tpl-field-name {
  font-size: 12px;
  font-weight: 500;
  color: var(--graphite);
}
.tpl-field-desc {
  font-size: 11px;
  color: var(--slate);
  line-height: 1.4;
}
.template-preview-empty {
  font-size: 12px;
  color: #c0c4cc;
}
</style>
