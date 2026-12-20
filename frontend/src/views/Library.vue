<template>
  <div class="library-page">
    <div class="page-header">
      <div class="page-header-bar"></div>
      <h2>{{ $t('library.title') }}</h2>
    </div>
    <p class="desc">{{ $t('library.desc') }}</p>

    <el-card class="upload-card">
      <template #header>
        <span>{{ $t('library.uploadTitle') }}</span>
      </template>
      <el-upload
        ref="uploadRef"
        drag
        multiple
        v-model:file-list="uploadFiles"
        :auto-upload="false"
        :on-change="handleFileChange"
        accept=".pdf"
      >
        <el-icon :size="40"><UploadFilled /></el-icon>
        <div>{{ $t('library.dragHint') }}<em>{{ $t('library.clickToUpload') }}</em></div>
      </el-upload>
      <el-button
        type="primary"
        :loading="uploading"
        @click="handleUpload"
        :disabled="uploadFiles.length === 0"
        style="margin-top: 16px"
      >
        {{ $t('library.uploadButton') }}
      </el-button>
      <div v-if="uploading || uploadError || uploadResults.length" class="upload-results">
        <div class="upload-results-head">
          <span class="upload-results-title">{{ $t('library.uploadResultTitle') }}</span>
          <span v-if="uploadFinishedAt" class="upload-results-time">
            {{ $t('library.uploadResultAt', { time: formatTime(uploadFinishedAt) }) }}
          </span>
          <el-button v-if="!uploading" size="small" link @click="resetUploadResults">
            {{ $t('library.uploadResultClear') }}
          </el-button>
        </div>
        <div v-if="uploading" class="upload-result-running">{{ $t('library.uploadResultRunning') }}</div>
        <div v-if="uploadError" class="upload-result-row">
          <el-tag size="small" type="danger">{{ $t('library.resultRejected') }}</el-tag>
          <span class="upload-result-reason">{{ $t('library.msgUploadFailed', { msg: uploadError }) }}</span>
        </div>
        <div v-for="(item, idx) in uploadResults" :key="idx" class="upload-result-row">
          <el-tag size="small" :type="isStored(item.status) ? 'success' : 'danger'">
            {{ isStored(item.status) ? $t('library.resultStored') : $t('library.resultRejected') }}
          </el-tag>
          <span class="upload-result-name">{{ item.filename || item.title }}</span>
          <span class="upload-result-meta">{{ describeUploaded(item) }}</span>
          <span v-if="item.error" class="upload-result-reason">{{ item.error }}</span>
          <el-button
            v-if="item.upgrade_suggested && !isSingleUser()"
            size="small"
            type="primary"
            link
            @click="upgradeVisible = true"
          >
            {{ $t('library.upgradeCta') }}
          </el-button>
        </div>
      </div>
    </el-card>

    <el-card style="margin-top: 20px">
      <template #header>
        <div style="display: flex; justify-content: space-between; align-items: center">
          <span>{{ $t('library.papersCount', { count: papers.length }) }}</span>
        </div>
      </template>

      <el-row :gutter="16" style="margin-bottom: 16px">
        <el-col :span="18">
          <el-input
            v-model="searchQuery"
            :placeholder="$t('library.searchPlaceholder')"
            clearable
          />
        </el-col>
        <el-col :span="6">
          <el-select v-model="categoryFilter" :placeholder="$t('library.categoryFilterPlaceholder')">
            <el-option :label="$t('library.categoryAll')" value="" />
            <el-option :label="$t('library.categoryNone')" value="未分类" />
            <el-option :label="$t('library.categoryAttention')" value="注意力机制" />
            <el-option :label="$t('library.categoryLLM')" value="大模型" />
            <el-option :label="$t('library.categoryVision')" value="计算机视觉" />
            <el-option :label="$t('library.categoryNLP')" value="自然语言处理" />
            <el-option :label="$t('library.categoryRL')" value="强化学习" />
          </el-select>
        </el-col>
      </el-row>

      <div v-if="filteredPapers.length === 0" class="empty">
        <el-empty :description="$t('library.empty')">
          <!-- 首次使用的引导：没配模型时先引导配 Key，否则上传后也没法解析 -->
          <template #default>
            <div class="empty-guide">
              <p v-if="!llmReady" class="empty-guide-warn">
                {{ $t('library.emptyNeedLlm') }}
              </p>
              <el-button v-if="!llmReady" type="primary" @click="openLlmSettings">
                {{ $t('llmConfig.menuLabel') }}
              </el-button>
            </div>
          </template>
        </el-empty>
      </div>

      <el-table :data="filteredPapers" v-else stripe>
        <el-table-column prop="title" min-width="300">
          <template #header>
            <span>{{ $t('library.title') }}</span>
            <el-tooltip placement="top" :show-after="200">
              <template #content>
                {{ $t('library.titleTip') }}
              </template>
              <el-icon class="meta-tip-icon"><WarningFilled /></el-icon>
            </el-tooltip>
          </template>
        </el-table-column>
        <el-table-column prop="filename" :label="$t('library.filename')" width="200" />
        <el-table-column :label="$t('library.size')" width="100">
          <template #default="{ row }">
            {{ (row.file_size / 1024 / 1024).toFixed(1) }}MB
          </template>
        </el-table-column>
        <el-table-column :label="$t('library.category')" width="150">
          <template #default="{ row }">
            <el-select
              v-model="row.category"
              :placeholder="$t('library.categoryNone')"
              @change="handleCategoryChange(row)"
              size="small"
            >
              <el-option :label="$t('library.categoryNone')" value="" />
              <el-option :label="$t('library.categoryAttention')" value="注意力机制" />
              <el-option :label="$t('library.categoryLLM')" value="大模型" />
              <el-option :label="$t('library.categoryVision')" value="计算机视觉" />
              <el-option :label="$t('library.categoryNLP')" value="自然语言处理" />
              <el-option :label="$t('library.categoryRL')" value="强化学习" />
            </el-select>
          </template>
        </el-table-column>
        <el-table-column :label="$t('library.actions')" width="150">
          <template #default="{ row }">
            <el-button size="small" @click="handleEdit(row)" :title="$t('library.editTitle')">
              <el-icon><Edit /></el-icon>
            </el-button>
            <el-button type="danger" size="small" @click="handleDelete(row)" :title="$t('library.deletePaper')">
              <el-icon><Delete /></el-icon>
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="editVisible" :title="$t('library.editTitle')" width="520px">
      <div style="font-size: 12px; color: #909399; margin-bottom: 12px">
        {{ $t('library.editTip') }}
      </div>
      <el-form label-width="90px">
        <el-form-item :label="$t('library.title')" required>
          <el-input v-model="editForm.title" maxlength="300" />
        </el-form-item>
        <el-form-item :label="$t('library.category')">
          <el-select v-model="editForm.category" style="width: 100%">
            <el-option :label="$t('library.categoryNone')" value="" />
            <el-option :label="$t('library.categoryAttention')" value="注意力机制" />
            <el-option :label="$t('library.categoryLLM')" value="大模型" />
            <el-option :label="$t('library.categoryVision')" value="计算机视觉" />
            <el-option :label="$t('library.categoryNLP')" value="自然语言处理" />
            <el-option :label="$t('library.categoryRL')" value="强化学习" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">{{ $t('common.cancel') }}</el-button>
        <el-button type="primary" @click="saveEdit">{{ $t('common.save') }}</el-button>
      </template>
    </el-dialog>

    <UpgradeDialog v-model="upgradeVisible" />
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { libraryApi } from '../api/library'
import UpgradeDialog from '../components/UpgradeDialog.vue'
import { useLibraryUpload } from '../composables/useLibraryUpload'
import { useQuota } from '../composables/useQuota'
import { useI18n } from 'vue-i18n'
import { hasLlmConfig } from '../composables/useLlmConfig'
import { isSingleUser } from '../config'

const { t } = useI18n()

const papers = ref([])
const searchQuery = ref('')
const categoryFilter = ref('')
const uploadFiles = ref([])

// 首次使用引导：单机版没有服务端密钥，用户必须先配自己的模型才能解析论文
const llmReady = ref(true)
const openLlmSettings = () => {
  window.dispatchEvent(new CustomEvent('llm:open-settings'))
}

const { usage: quotaUsage, plan: quotaPlan, loadUsage, isExhausted, isNear } = useQuota()
const editVisible = ref(false)
const editForm = ref({ id: '', title: '', category: '' })

const filteredPapers = computed(() => {
  let result = papers.value
  if (searchQuery.value) {
    const query = searchQuery.value.toLowerCase()
    result = result.filter(paper =>
      paper.title.toLowerCase().includes(query) ||
      (paper.authors && paper.authors.toLowerCase().includes(query))
    )
  }
  if (categoryFilter.value) {
    if (categoryFilter.value === '未分类') {
      result = result.filter(paper => !paper.category || paper.category === '')
    } else {
      result = result.filter(paper => paper.category === categoryFilter.value)
    }
  }
  return result
})

const MAX_UPLOAD_COUNT = 5

const upgradeVisible = ref(false)
const { uploadResults, uploadError, uploadFinishedAt, uploading, runUpload, resetUploadResults, recordBlockedUpload } = useLibraryUpload()

const STORED_STATUSES = ['success', 'partial']

const isStored = (status) => STORED_STATUSES.includes(status)

const formatFileSize = (sizeKb) => {
  if (!sizeKb) return ''
  return sizeKb >= 1024 ? `${(sizeKb / 1024).toFixed(1)}MB` : `${sizeKb}KB`
}

const describeUploaded = (item) => {
  const parts = []
  const size = formatFileSize(item.size_kb)
  if (size) parts.push(size)
  if (item.pages) parts.push(`${item.pages}${t('library.pagesSuffix')}`)
  return parts.join(' · ')
}

const formatTime = (iso) => {
  if (!iso) return ''
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleTimeString()
}

const handleFileChange = (file, files) => {
  resetUploadResults()
  if (files.length > MAX_UPLOAD_COUNT) {
    files.splice(MAX_UPLOAD_COUNT)
    ElMessage.warning(t('library.msgMaxUpload', { count: MAX_UPLOAD_COUNT }))
  }
}

const handleUpload = async () => {
  const files = uploadFiles.value.map((f) => f.raw).filter(Boolean)
  if (files.length === 0) return
  if (isExhausted('papers')) {
    const message = t('library.msgCapacityFull')
    ElMessage.error(message)
    recordBlockedUpload(message)
    return
  }
  if (isNear('papers')) {
    ElMessage.warning(t('library.msgCapacityNear'))
  }
  try {
    const result = await runUpload(files)
    const uploaded = result.uploaded || []
    const stored = result.success_count ?? result.count ?? 0
    const failed = result.failed_count ?? Math.max(uploaded.length - stored, 0)
    if (failed > 0) {
      ElMessage.warning(t('library.msgUploadPartial', { success: stored, failed }))
    } else {
      ElMessage.success(t('library.msgUploadSuccess', { count: stored }))
    }
    uploadFiles.value = []
    await loadPapers()
    await loadUsage()
  } catch (error) {
    ElMessage.error(t('library.msgUploadFailed', { msg: error.message }))
  }
}

const handleCategoryChange = async (paper) => {
  try {
    await libraryApi.updateCategory(paper.id, paper.category || '')
    ElMessage.success(t('library.msgCategoryUpdated'))
  } catch (error) {
    ElMessage.error(t('library.msgUpdateFailed', { msg: error.message }))
  }
}

const handleEdit = (row) => {
  editForm.value = {
    id: row.id,
    title: row.title || '',
    category: row.category || '',
  }
  editVisible.value = true
}

const saveEdit = async () => {
  if (!editForm.value.title || !editForm.value.title.trim()) {
    ElMessage.warning(t('library.msgTitleRequired'))
    return
  }
  try {
    await libraryApi.updatePaper(editForm.value.id, {
      title: editForm.value.title.trim(),
      category: editForm.value.category,
    })
    ElMessage.success(t('library.msgAttributesUpdated'))
    editVisible.value = false
    await loadPapers()
  } catch (error) {
    ElMessage.error(t('library.msgUpdateFailed', { msg: error.message }))
  }
}

const handleDelete = async (paper) => {
  try {
    await ElMessageBox.confirm(t('library.confirmDelete', { title: paper.title }), t('library.deleteTitle'), { confirmButtonText: t('common.confirm'), cancelButtonText: t('common.cancel'),
      type: 'warning',
    })
    await libraryApi.deletePaper(paper.id)
    ElMessage.success(t('library.msgDeleted'))
    await loadPapers()
  } catch (error) {
    if (error !== 'cancel') {
      ElMessage.error(t('library.msgDeleteFailed', { msg: error.message }))
    }
  }
}

const loadPapers = async () => {
  try {
    const result = await libraryApi.listPapers(searchQuery.value, categoryFilter.value)
    papers.value = result.papers
  } catch (error) {
    ElMessage.error(t('library.msgLoadFailed', { msg: error.message }))
  }
}

onMounted(async () => {
  // 单机版没有服务端密钥：没配自己的模型时给出引导
  llmReady.value = !isSingleUser() || hasLlmConfig()
  window.addEventListener('llm:settings-changed', refreshLlmReady)
  await loadUsage()
  await loadPapers()
})

const refreshLlmReady = () => {
  llmReady.value = !isSingleUser() || hasLlmConfig()
}

onUnmounted(() => window.removeEventListener('llm:settings-changed', refreshLlmReady))
</script>

<style scoped>
.library-page {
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
.meta-tip-icon {
  margin-left: 6px;
  vertical-align: -2px;
  color: #e6a23c;
  cursor: help;
}

.upload-card {
  margin-bottom: 20px;
}
.empty {
  padding: 40px 0;
}

.upload-results {
  margin-top: 16px;
  padding: 12px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  background: var(--el-fill-color-lighter);
}
.upload-results-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
.upload-results-title {
  font-size: 13px;
  font-weight: 600;
}
.upload-results-time {
  flex: 1;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.upload-result-running {
  font-size: 13px;
  color: var(--el-text-color-secondary);
  padding: 4px 0;
}
.upload-result-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 13px;
  padding: 4px 0;
}
.upload-result-name {
  flex: 1;
  min-width: 160px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.upload-result-meta {
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}
.upload-result-reason {
  flex-basis: 100%;
  color: var(--el-color-danger);
}

/* 首次使用引导 */
.empty-guide {
  margin-top: 8px;
  text-align: center;
}

.empty-guide-warn {
  margin: 0 0 12px;
  color: var(--amber);
  font-size: 13px;
}
</style>
