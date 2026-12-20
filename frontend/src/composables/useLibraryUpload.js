// -*- coding: utf-8 -*-
// 上传状态提到模块级：离开文献库页面（组件卸载）或刷新后，结果依然可见
import { ref } from 'vue'
import { libraryApi } from '../api/library'
import { saveUploadResults, loadUploadResults, clearUploadResults } from '../utils/uploadResultsStorage'

const persisted = loadUploadResults()

const uploadResults = ref(persisted ? persisted.results : [])
const uploadError = ref(persisted ? persisted.error : '')
const uploadFinishedAt = ref(persisted ? persisted.at : '')
const uploading = ref(false)

const persist = () => {
  if (!uploadResults.value.length && !uploadError.value) {
    clearUploadResults()
    return
  }
  saveUploadResults({
    results: uploadResults.value,
    error: uploadError.value,
    at: uploadFinishedAt.value,
  })
}

export function useLibraryUpload() {
  const resetUploadResults = () => {
    uploadResults.value = []
    uploadError.value = ''
    uploadFinishedAt.value = ''
    clearUploadResults()
  }

  const runUpload = async (files) => {
    uploading.value = true
    uploadError.value = ''
    try {
      const result = await libraryApi.uploadPapers(files)
      uploadResults.value = result.uploaded || []
      uploadFinishedAt.value = new Date().toISOString()
      persist()
      return result
    } catch (error) {
      uploadResults.value = []
      uploadError.value = (error && error.message) || String(error)
      uploadFinishedAt.value = new Date().toISOString()
      persist()
      throw error
    } finally {
      uploading.value = false
    }
  }

  const recordBlockedUpload = (message) => {
    uploadResults.value = []
    uploadError.value = message || ''
    uploadFinishedAt.value = new Date().toISOString()
    persist()
  }

  return {
    uploadResults,
    uploadError,
    uploadFinishedAt,
    uploading,
    runUpload,
    resetUploadResults,
    recordBlockedUpload,
  }
}
