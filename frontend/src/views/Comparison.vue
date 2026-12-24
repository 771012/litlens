<template>
  <div class="comparison-page" :class="{ 'has-report': !!reportResult }">
    <div class="page-header"><div class="page-header-bar"></div><h2>{{ $t('comparison.title') }}</h2></div>
    <p class="desc">{{ $t('comparison.desc') }}</p>

    <el-dialog
      v-model="comparing"
      :title="$t('comparison.generatingTitle')"
      :close-on-click-modal="false"
      :close-on-press-escape="false"
      :show-close="false"
      width="400px"
      align-center
    >
      <div style="text-align: center; padding: 20px">
        <el-progress :percentage="compareProgress" :stroke-width="12" />
        <p style="margin-top: 16px; color: #606266">{{ compareStatus }}</p>
        <p style="margin-top: 8px; color: #909399; font-size: 12px">
          {{ $t('comparison.waitHint') }}
        </p>
      </div>
    </el-dialog>

        <el-card v-loading="papersLoading">
      <template #header>
        <div style="display: flex; justify-content: space-between; align-items: center">
          <span>{{ $t('comparison.selectPapers', { max: maxPapersPerComparison }) }}</span>
          <div style="display: flex; gap: 8px; align-items: center; flex-wrap: wrap">
            <el-tag v-if="selectedIds.length" size="small" effect="plain" round type="primary">
              {{ $t('comparison.selectedCount', { count: selectedIds.length }) }}
            </el-tag>
            <el-select v-model="categoryFilter" :placeholder="$t('comparison.categoryFilterPlaceholder')" style="width: 140px" size="small" filterable allow-create default-first-option>
              <el-option :label="$t('comparison.categoryAll')" value="" />
              <el-option :label="$t('comparison.categoryNone')" value="未分类" />
              <el-option v-for="cat in categoryList" :key="cat" :label="cat" :value="cat" />
            </el-select>
            <el-checkbox :model-value="selectAll" :indeterminate="isIndeterminate" size="small" @change="handleSelectAll">
              {{ $t('comparison.selectAll') }}
            </el-checkbox>
          </div>
        </div>
      </template>
      <div v-if="filteredPapers.length" class="paper-grid">
        <div
          v-for="paper in filteredPapers"
          :key="paper.id"
          class="paper-card"
          :class="{
            selected: selectedIds.includes(paper.id),
            'not-extracted': !paper.extracted,
            disabled: !selectedIds.includes(paper.id) && selectedIds.length >= maxPapersPerComparison
          }"
          :title="paper.title"
          @click="togglePaper(paper)"
        >
          <div class="paper-check">
            <el-icon v-if="selectedIds.includes(paper.id)" class="paper-check-icon"><CircleCheckFilled /></el-icon>
            <span v-else class="paper-check-ring"></span>
          </div>
          <div class="paper-card-body">
            <div class="paper-card-title">{{ paper.title }}</div>
            <div class="paper-card-meta">{{ paper.filename }}</div>
            <div class="paper-card-status">
              <el-tag v-if="paper.extracted" size="small" type="success" effect="plain">
                {{ $t('comparison.extracted') }}
              </el-tag>
              <template v-else>
                <el-tag size="small" type="info" effect="plain">
                  {{ $t('comparison.notExtracted') }}
                </el-tag>
                <a class="paper-card-link" @click.stop="goExtraction(paper.id)">
                  {{ $t('comparison.goExtract') }}
                </a>
              </template>
            </div>
          </div>
        </div>
      </div>
      <el-empty v-if="!papersLoading && filteredPapers.length === 0" :description="$t('comparison.emptyCategory')" :image-size="40" />
    </el-card>

    <el-card v-if="selectedIds.length >= 2" style="margin-top: 16px">
      <el-button type="primary" :disabled="comparing" @click="runComparison">
        {{ $t('comparison.runComparison') }}
      </el-button>
    </el-card>

        <el-alert
      v-if="selectedIds.length >= maxPapersPerComparison"
      type="warning"
      style="margin-top: 16px"
    >
      {{ $t('comparison.atLimitAlert', { count: selectedIds.length, max: maxPapersPerComparison }) }}
    </el-alert>
<el-alert
      v-else-if="selectedIds.length > 0 && selectedIds.length < 2"
      type="info"
      style="margin-top: 16px"
    >
      {{ $t('comparison.needTwoAlert', { count: selectedIds.length }) }}
    </el-alert>

    <el-card v-loading="historyLoading" style="margin-top: 16px">
      <template #header>{{ $t('comparison.history') }}</template>
      <div v-if="!historyLoading && historyList.length === 0" class="placeholder">{{ $t('comparison.noHistory') }}</div>
      <div v-else>
        <div
          v-for="item in historyList"
          :key="item.id"
          class="history-item"
          :class="{ active: currentComparisonId === item.id }"
          @click="openHistory(item)"
        >
          <span class="history-titles">{{ (item.titles || []).join(' vs ') }}</span>
          <span class="history-meta">
            {{ item.compare_time }}
            <el-tag v-if="item.edited" size="small" type="info" effect="plain">{{ $t('comparison.edited') }}</el-tag>
            <el-button
              size="small"
              link
              type="danger"
              class="history-delete-btn"
              @click.stop="deleteHistory(item)"
            >{{ $t('comparison.delete') }}</el-button>
          </span>
        </div>
      </div>
    </el-card>

    <!-- 双栏布局: 报告 + 引用面板 -->
    <div v-if="reportResult" class="report-layout">
      <div class="report-main">
        <el-card>
          <template #header>
            <div class="report-header">
              <span>{{ $t('comparison.reportTitle') }}</span>
              <el-tag v-if="reportResult" size="small" type="info" effect="plain" class="ai-badge-tag">{{ $t('common.aiGenerated') }}</el-tag>
              <el-space>
                <el-button v-if="!editingReport" size="small" type="primary" @click="startEditReport">{{ $t('comparison.edit') }}</el-button>
                <template v-else>
                  <el-button size="small" type="primary" @click="saveReport">{{ $t('common.save') }}</el-button>
                  <el-button size="small" @click="cancelEditReport">{{ $t('common.cancel') }}</el-button>
                </template>
                <el-button size="small" @click="copyReport">{{ $t('comparison.copy') }}</el-button>
                <el-button size="small" @click="downloadReport">{{ $t('comparison.download') }}</el-button>
                <ContentFeedback
                  v-if="currentComparisonId"
                  module="comparison"
                  :target-id="currentComparisonId"
                />
              </el-space>
            </div>
          </template>
          <el-input
            v-if="editingReport"
            v-model="reportDraft"
            type="textarea"
            :rows="24"
            class="report-editor"
          />
          <div v-else class="markdown-body citation-body" ref="reportEl" @click="handleReportClick" v-html="renderedReport" />
        </el-card>
      </div>

      <div class="citation-panel" :class="{ collapsed: panelCollapsed }">
        <div class="panel-toggle" @click="panelCollapsed = !panelCollapsed">
          <span v-if="panelCollapsed">&#9664; {{ $t('comparison.referencePanel') }}</span>
          <span v-else>&#9654;</span>
        </div>
        <div v-show="!panelCollapsed" class="panel-content">
          <div class="panel-header">
            <h4>{{ $t('comparison.referencePanel') }}</h4>
            <span class="citation-count">{{ $t('comparison.citationCount', { count: safeEntries.length }) }}</span>
          </div>

          <div v-for="group in safeGroups" :key="group.label" class="citation-group">
            <div
              v-for="cite in group.items"
              :key="cite.id"
              :id="'cite-panel-' + cite.id"
              class="citation-item"
              :class="{ active: activeCitation === cite.id }"
              @click="scrollToCitationInReport(cite.id)"
            >
              <div class="citation-item-header">
                <span class="citation-badge" :style="{ background: safeColor(cite.paperLabel) }">{{ cite.id }}</span>
                <span class="citation-query">{{ cite.type === 'structured' ? (cite.section || '') : (cite.query || '') }}</span>
              </div>
              <el-button
                v-if="cite.type === 'structured'"
                size="small"
                type="success"
                plain
                class="citation-view-btn"
                @click.stop="viewStructured(cite)"
              >
                {{ $t('comparison.viewStructured') }}
              </el-button>
              <div v-else-if="cite.pageStart" class="citation-page">
                {{ $t('comparison.pageLabel', { start: cite.pageStart, end: (cite.pageEnd && cite.pageEnd !== cite.pageStart ? '-' + cite.pageEnd : '') }) }}
              </div>
              <div v-if="cite.type === 'structured'" class="citation-text">
                <span class="citation-field">{{ cite.field }}:</span> {{ truncateText(cite.value, 300) }}
              </div>
              <div v-else class="citation-text">{{ truncateText(cite.text, 300) }}</div>
            </div>
          </div>

          <el-empty v-if="safeEntries.length === 0" :description="$t('comparison.noCitations')" :image-size="40" />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, watch, onMounted, nextTick } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { marked } from 'marked'
import { libraryApi } from '../api/library'
import { comparisonApi } from '../api/comparison'
import ContentFeedback from '../components/ContentFeedback.vue'
import { authApi } from '../api/auth'
import { useQuota } from '../composables/useQuota'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

marked.setOptions({ gfm: true, breaks: true, headerIds: false })

const papers = ref([])
const selectedIds = ref([])
const comparing = ref(false)
const compareProgress = ref(0)
const compareStatus = ref('')
const reportResult = ref('')
const citations = ref({})
const activeCitation = ref('')
const panelCollapsed = ref(false)
const reportEl = ref(null)
const historyList = ref([])
const currentComparisonId = ref('')
const editingReport = ref(false)
const reportDraft = ref('')
const categoryFilter = ref('')
const maxPapersPerComparison = ref(10)

let progressTimer = null

const LABEL_COLORS = [
  '#4A6FA5', '#D4915E', '#6B8E6B', '#9B6B9B',
  '#5E83BD', '#C45C5C', '#7B8DAA', '#B8860B',
]

/**
 * 安全获取标签颜色，任何非法输入都返回默认色
 */
const safeColor = (label) => {
  if (!label || typeof label !== 'string' || label.length === 0) {
    return LABEL_COLORS[0]
  }
  const code = label.charCodeAt(0)
  if (code < 65 || code > 90) {
    return LABEL_COLORS[0]
  }
  return LABEL_COLORS[(code - 65) % LABEL_COLORS.length]
}

/**
 * 安全引用条目列表：过滤掉任何数据不完整的条目
 */
const pickField = (obj, camelKey, snakeKey) => {
  const value = obj[camelKey]
  if (value !== undefined && value !== null) return value
  return obj[snakeKey]
}

const safeEntries = computed(() => {
  try {
    if (!citations.value || typeof citations.value !== 'object') return []
    return Object.entries(citations.value)
      .filter(([id, cite]) => id && cite && typeof cite === 'object')
      .map(([id, cite]) => ({
        id,
        paperLabel: pickField(cite, 'paperLabel', 'paper_label'),
        paperTitle: pickField(cite, 'paperTitle', 'paper_title'),
        text: cite.text || '',
        query: cite.query || '',
        type: cite.type || 'quote',
        section: cite.section || '',
        field: cite.field || '',
        value: cite.value || '',
        paperId: pickField(cite, 'paperId', 'paper_id'),
        pageStart: pickField(cite, 'pageStart', 'page_start'),
        pageEnd: pickField(cite, 'pageEnd', 'page_end'),
      }))
      .sort((a, b) => a.id.localeCompare(b.id))
  } catch {
    return []
  }
})

/**
 * 按论文安全分组
 */
const categoryList = computed(() => {
  const cats = new Set()
  for (const p of papers.value) {
    if (p.category && p.category.trim()) {
      cats.add(p.category.trim())
    }
  }
  return Array.from(cats).sort()
})

const filteredPapers = computed(() => {
  let result = papers.value
  if (categoryFilter.value) {
    if (categoryFilter.value === '未分类') {
      result = result.filter(p => !p.category || !p.category.trim())
    } else {
      result = result.filter(p => p.category === categoryFilter.value)
    }
  }
  return result
})

const selectablePapers = computed(() => filteredPapers.value.filter(p => p.extracted))

const selectAll = computed(() => {
  const visible = selectablePapers.value
  if (!visible.length) return false
  const selectedVisible = visible.filter(p => selectedIds.value.includes(p.id))
  return selectedVisible.length === visible.length
})
const isIndeterminate = computed(() => {
  const visible = selectablePapers.value
  const selectedCount = visible.filter(p => selectedIds.value.includes(p.id)).length
  return selectedCount > 0 && selectedCount < visible.length
})

const handleSelectAll = (val) => {
  const visible = selectablePapers.value
  if (val) {
    const existing = selectedIds.value.filter(id => visible.some(p => p.id === id))
    const remaining = maxPapersPerComparison.value - existing.length
    if (remaining > 0) {
      const toAdd = visible
        .filter(p => !selectedIds.value.includes(p.id))
        .slice(0, remaining)
      selectedIds.value = [...existing, ...toAdd.map(p => p.id)]
    }
  } else {
    selectedIds.value = selectedIds.value.filter(id => !visible.some(p => p.id === id))
  }
}

const goExtraction = (id) => {
  window.open('/extraction?paper=' + encodeURIComponent(id), '_blank')
}

const togglePaper = (paper) => {
  const id = paper.id
  const idx = selectedIds.value.indexOf(id)
  if (idx >= 0) {
    selectedIds.value = selectedIds.value.filter(x => x !== id)
  } else {
    if (!paper.extracted) {
      ElMessage.warning(t('comparison.msgNotExtracted', { title: paper.title }))
      return
    }
    if (selectedIds.value.length >= maxPapersPerComparison.value) {
      ElMessage.warning(t('comparison.msgMaxPapers', { count: maxPapersPerComparison.value }))
      return
    }
    selectedIds.value = [...selectedIds.value, id]
  }
}


const safeGroups = computed(() => {
  try {
    const groups = {}
    for (const entry of safeEntries.value) {
      const key = entry.paperLabel
      if (!groups[key]) {
        groups[key] = {
          label: key,
          paperTitle: entry.paperTitle,
          items: [],
        }
      }
      groups[key].items.push(entry)
    }
    return Object.values(groups).sort((a, b) => a.label.localeCompare(b.label))
  } catch {
    return []
  }
})

/**
 * 安全渲染 Markdown 并插入引用徽章
 */
const renderedReport = computed(() => {
  try {
    if (!reportResult.value) return ''
    let html = marked.parse(reportResult.value)
    html = html.replace(/\[([A-Z](?:-S\d+|\d+))\]/g, (match) => {
      try {
        const id = match.slice(1, -1)
        const cite = citations.value && citations.value[id]
        if (!cite) return match
        const color = safeColor(cite.paperLabel)
        const title = cite.paperTitle ? cite.paperTitle.replace(/"/g, '&quot;') : ''
        return `<span class="citation-ref" data-citation="${id}" style="background:${color}20;color:${color};border-color:${color}40" title="${title}">${match}</span>`
      } catch {
        return match
      }
    })
    return html
  } catch {
    return reportResult.value || ''
  }
})

const startProgress = () => {
  compareProgress.value = 10
  compareStatus.value = t('comparison.statusRetrieving')
  progressTimer = setInterval(function () {
    if (compareProgress.value < 40) {
      compareProgress.value += 3
      compareStatus.value = t('comparison.statusRetrievingContent')
    } else if (compareProgress.value < 70) {
      compareProgress.value += 2
      compareStatus.value = t('comparison.statusGeneratingTable')
    } else if (compareProgress.value < 90) {
      compareProgress.value += 1
      compareStatus.value = t('comparison.statusAnalyzing')
    }
  }, 3000)
}

const stopProgress = (success) => {
  if (progressTimer) {
    clearInterval(progressTimer)
    progressTimer = null
  }
  if (success) {
    compareProgress.value = 100
    compareStatus.value = t('comparison.statusDone')
  }
}

const papersLoading = ref(false)
const historyLoading = ref(false)

const loadPapers = async () => {
  papersLoading.value = true
  try {
    const result = await libraryApi.listPapers()
    papers.value = result.papers || []
  } catch (error) {
    ElMessage.error(t('comparison.loadFailed', { msg: error.message }))
  } finally {
    papersLoading.value = false
  }
}

const { usage: quotaUsage, plan: quotaPlan, loadUsage, isExhausted, isNear } = useQuota()

const loadUsageLimit = async () => {
  try {
    await loadUsage()
    maxPapersPerComparison.value = quotaUsage.value?.papers_per_comparison?.limit || 3
  } catch (error) {
    maxPapersPerComparison.value = 3
  }
}

const runComparison = async () => {
  if (isExhausted('comparisons_per_day')) {
    ElMessage.error(t('comparison.dailyLimit'))
    return
  }
  if (isNear('comparisons_per_day')) {
    ElMessage.warning(t('comparison.dailyNear'))
  }
  comparing.value = true
  startProgress()
  try {
    const result = await comparisonApi.compare(selectedIds.value)
    if (result && result.report) reportResult.value = result.report
    if (result && result.citations && typeof result.citations === 'object') {
      citations.value = result.citations
    }
    currentComparisonId.value = result.comparison_id || ''
    stopProgress(true)
    setTimeout(function () { comparing.value = false }, 1000)
    ElMessage.success(t('comparison.compareDone'))
  } catch (error) {
    stopProgress(false)
    comparing.value = false
    ElMessage.error(t('comparison.compareFailed', { msg: error.message || t('comparison.unknownError') }))
  }
}

const truncateText = (text, maxLen) => {
  if (!text) return ''
  return text.length > maxLen ? text.slice(0, maxLen) + '...' : text
}

const handleReportClick = (event) => {
  const target = event.target.closest('.citation-ref')
  if (!target) return
  const citationId = target.getAttribute('data-citation')
  if (!citationId) return

  activeCitation.value = citationId
  if (panelCollapsed.value) panelCollapsed.value = false

  nextTick(() => {
    const panelItem = document.getElementById('cite-panel-' + citationId)
    if (panelItem) {
      panelItem.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }
  })
}

const scrollToCitationInReport = (citationId) => {
  activeCitation.value = citationId
  if (reportEl.value) {
    const refs = reportEl.value.querySelectorAll('.citation-ref[data-citation="' + citationId + '"]')
    if (refs.length > 0) {
      refs[0].scrollIntoView({ behavior: 'smooth', block: 'center' })
    }
  }
}

const viewStructured = (cite) => {
  if (!cite.paperId) {
    ElMessage.warning(t('comparison.cannotLocate'))
    return
  }
  window.open('/extraction?paper=' + cite.paperId, '_blank')
}

const copyReport = () => {
  navigator.clipboard.writeText(reportResult.value)
  ElMessage.success(t('comparison.copied'))
}

const downloadReport = () => {
  const blob = new Blob([reportResult.value], { type: 'text/markdown' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = 'literature_comparison_report.md'
  a.click()
  URL.revokeObjectURL(url)
}

const loadHistory = async () => {
  historyLoading.value = true
  try {
    const result = await comparisonApi.listHistory()
    historyList.value = result.history || []
  } catch (error) {
    ElMessage.error(t('comparison.loadHistoryFailed', { msg: error.message }))
  } finally {
    historyLoading.value = false
  }
}

const openHistory = async (item) => {
  try {
    const detail = await comparisonApi.getById(item.id)
    currentComparisonId.value = detail.id
    reportResult.value = detail.edited_result || detail.report || ''
    citations.value = detail.citations || {}
    editingReport.value = false
    panelCollapsed.value = false
  } catch (error) {
    ElMessage.error(t('comparison.loadDetailFailed', { msg: error.message }))
  }
}

const deleteHistory = async (item) => {
  try {
    await ElMessageBox.confirm(t('comparison.confirmDeleteHistory'), t('comparison.deleteHistoryTitle'), {
      type: 'warning',
      confirmButtonText: t('common.delete'),
      cancelButtonText: t('common.cancel'),
    })
  } catch {
    return
  }
  try {
    await comparisonApi.delete(item.id)
    if (currentComparisonId.value === item.id) {
      reportResult.value = ''
      citations.value = {}
      currentComparisonId.value = ''
      editingReport.value = false
      reportDraft.value = ''
      panelCollapsed.value = false
    }
    await loadHistory()
    ElMessage.success(t('comparison.deleted'))
  } catch (error) {
    ElMessage.error(t('comparison.deleteFailed', { msg: error.message }))
  }
}

const startEditReport = () => {
  reportDraft.value = reportResult.value
  editingReport.value = true
}

const cancelEditReport = () => {
  editingReport.value = false
  reportDraft.value = ''
}

const saveReport = async () => {
  if (!currentComparisonId.value) return
  try {
    await comparisonApi.updateReport(currentComparisonId.value, reportDraft.value)
    reportResult.value = reportDraft.value
    editingReport.value = false
    await loadHistory()
    ElMessage.success(t('comparison.reportSaved'))
  } catch (error) {
    ElMessage.error(t('comparison.saveFailed', { msg: error.message }))
  }
}

onMounted(() => { loadPapers(); loadHistory(); loadUsageLimit() })
</script>

<style scoped>
.comparison-page { max-width: 1200px; }
.comparison-page.has-report { max-width: 100%; }
.desc { color: var(--slate); font-size: 13px; margin-bottom: 24px; }
.page-header { display: flex; align-items: center; gap: 12px; margin-bottom: 6px; }
.page-header-bar { width: 4px; height: 24px; background: var(--amber); border-radius: 2px; flex-shrink: 0; }
.page-header h2 { font-family: 'Noto Serif SC', serif; font-size: 20px; font-weight: 700; color: var(--ink); margin: 0; }

.report-layout {
  display: flex;
  gap: 16px;
  margin-top: 20px;
  align-items: flex-start;
}

.report-main { flex: 1; min-width: 0; }

.report-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

/* 引用面板 */
.citation-panel {
  width: 380px;
  flex-shrink: 0;
  position: sticky;
  top: 24px;
  max-height: calc(100vh - 80px);
  display: flex;
  background: white;
  border: 1px solid var(--mist);
  border-radius: 8px;
  box-shadow: 0 1px 3px rgba(26, 28, 36, 0.04);
  overflow: hidden;
}

.citation-panel.collapsed {
  width: auto;
  max-height: none;
  position: sticky;
  top: 24px;
}

.panel-toggle {
  writing-mode: vertical-lr;
  padding: 12px 6px;
  cursor: pointer;
  font-size: 12px;
  color: var(--slate);
  background: var(--cream);
  border-right: 1px solid var(--mist);
  user-select: none;
  display: flex;
  align-items: center;
  justify-content: center;
  letter-spacing: 2px;
}

.citation-panel:not(.collapsed) .panel-toggle {
  writing-mode: horizontal-tb;
  padding: 8px;
}

.panel-toggle:hover { background: var(--mist); }

.panel-content {
  flex: 1;
  overflow-y: auto;
  min-width: 0;
}

.panel-header {
  padding: 14px 16px;
  border-bottom: 1px solid var(--mist);
  display: flex;
  justify-content: space-between;
  align-items: center;
  position: sticky;
  top: 0;
  background: white;
  z-index: 1;
}

.panel-header h4 {
  margin: 0;
  font-family: 'Noto Serif SC', serif;
  font-size: 14px;
  font-weight: 600;
  color: var(--ink);
}

.citation-count { font-size: 12px; color: var(--slate); }

.citation-group { border-bottom: 1px solid var(--mist); }
.citation-group:last-child { border-bottom: none; }

.group-title {
  padding: 10px 16px;
  background: var(--cream);
  display: flex;
  align-items: center;
  gap: 8px;
  position: sticky;
  top: 49px;
  z-index: 1;
}

.group-label {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border-radius: 4px;
  color: white;
  font-size: 12px;
  font-weight: 700;
  flex-shrink: 0;
}


.citation-item {
  padding: 10px 16px;
  border-bottom: 1px solid #F5F3EF;
  cursor: pointer;
  transition: background 0.15s ease;
}

.citation-item:last-child { border-bottom: none; }
.citation-item:hover { background: #FAF9F6; }

.citation-item.active {
  background: var(--sapphire-subtle);
  border-left: 3px solid var(--sapphire);
}

.citation-item-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}

.citation-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 2px 8px;
  border-radius: 4px;
  color: white;
  font-size: 11px;
  font-weight: 700;
  flex-shrink: 0;
}

.citation-query {
  font-size: 11px;
  color: var(--slate);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
}

.citation-page {
  display: inline-block;
  margin-top: 4px;
  padding: 1px 8px;
  border-radius: 4px;
  background: rgba(212, 145, 94, 0.12);
  font-size: 11px;
  color: var(--amber);
  font-weight: 600;
  white-space: nowrap;
}

.citation-view-btn {
  margin-top: 6px;
  width: 100%;
}

.citation-text {
  font-size: 12px;
  line-height: 1.6;
  color: var(--graphite);
  word-break: break-word;
}

/* 报告中的引用标记 */
.citation-body :deep(.citation-ref) {
  display: inline-flex;
  align-items: center;
  padding: 1px 6px;
  border-radius: 4px;
  font-size: 11px;
  font-weight: 700;
  cursor: pointer;
  border: 1px solid;
  margin: 0 2px;
  vertical-align: baseline;
  transition: all 0.15s ease;
  text-decoration: none;
}

.citation-body :deep(.citation-ref:hover) {
  transform: translateY(-1px);
  box-shadow: 0 2px 4px rgba(0,0,0,0.1);
}

/* Markdown 样式 */
.citation-body :deep(table) { border-collapse: collapse; width: 100%; margin: 16px 0; }
.citation-body :deep(table th),
.citation-body :deep(table td) { border: 1px solid var(--mist); padding: 8px 12px; text-align: left; }
.citation-body :deep(table th) { background-color: var(--cream); font-weight: bold; }
.citation-body :deep(table tr:nth-child(2n)) { background-color: #FAFAF8; }
.citation-body :deep(h1),
.citation-body :deep(h2),
.citation-body :deep(h3) { margin-top: 24px; margin-bottom: 16px; font-weight: 600; line-height: 1.25; }
.citation-body :deep(h1) { font-size: 1.5em; }
.citation-body :deep(h2) { font-size: 1.3em; }
.citation-body :deep(h3) { font-size: 1.1em; }
.citation-body :deep(p) { margin: 8px 0; line-height: 1.6; }
.citation-body :deep(ul),
.citation-body :deep(ol) { padding-left: 24px; margin: 8px 0; }
.citation-body :deep(li) { margin: 4px 0; }
.citation-body :deep(strong) { font-weight: 600; }
.citation-body :deep(code) { background: var(--cream); padding: 2px 6px; border-radius: 3px; font-size: 0.9em; }
.citation-body :deep(pre) { background: var(--cream); padding: 16px; border-radius: 6px; overflow-x: auto; }
.citation-body :deep(pre code) { background: transparent; padding: 0; }

.report-editor :deep(textarea) { font-family: 'Noto Serif SC', serif; font-size: 14px; line-height: 1.7; }
.history-item {
  display: flex; justify-content: space-between; align-items: center;
  padding: 10px 12px; border-radius: 8px; cursor: pointer; margin-bottom: 6px;
  border: 1px solid transparent; transition: all 0.2s;
}
.history-item:hover { background: #fafafa; }
.history-item.active { border-color: var(--amber); background: #fff8ec; }
.history-titles { font-size: 13px; color: var(--ink); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.history-meta { font-size: 12px; color: var(--slate); display: flex; align-items: center; gap: 6px; flex-shrink: 0; }
.history-delete-btn { padding: 0 4px; margin-left: 2px; }

/* 论文选择卡片 */
.paper-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
@media (max-width: 900px) {
  .paper-grid { grid-template-columns: 1fr; }
}
.paper-card {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 12px 14px;
  border: 1px solid var(--mist);
  border-radius: 8px;
  background: #fff;
  cursor: pointer;
  transition: border-color .15s, box-shadow .15s, background .15s;
}
.paper-card:hover {
  border-color: var(--sapphire-light);
  box-shadow: 0 2px 8px rgba(26, 28, 36, 0.06);
}
.paper-card.selected {
  border-color: var(--sapphire);
  background: var(--sapphire-subtle);
}
.paper-card.disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.paper-card.not-extracted {
  background: #fafafa;
  border-style: dashed;
}
.paper-card.not-extracted:hover {
  border-color: var(--mist);
  box-shadow: none;
}
.paper-check {
  flex-shrink: 0;
  width: 18px;
  height: 18px;
  margin-top: 2px;
  display: flex;
  align-items: center;
  justify-content: center;
}
.paper-check-icon {
  font-size: 18px;
  color: var(--sapphire);
}
.paper-check-ring {
  width: 16px;
  height: 16px;
  border: 1.5px solid var(--mist);
  border-radius: 50%;
  box-sizing: border-box;
}
.paper-card.selected .paper-check-ring { border-color: var(--sapphire); }
.paper-card-body { flex: 1; min-width: 0; }
.paper-card-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
  line-height: 1.4;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
}
.paper-card.selected .paper-card-title { color: var(--sapphire); }
.paper-card-meta {
  margin-top: 4px;
  font-size: 11px;
  color: var(--slate);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.paper-card-status {
  margin-top: 6px;
  display: flex;
  align-items: center;
  gap: 8px;
}
.paper-card-link {
  font-size: 11px;
  color: var(--sapphire);
  cursor: pointer;
  text-decoration: underline;
}
</style>
