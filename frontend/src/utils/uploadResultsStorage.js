// -*- coding: utf-8 -*-
// 上传结果的会话级持久化：路由切换/刷新后仍能回看每篇的上传结果
const STORAGE_KEY = 'litlens.library.uploadResults'

const getStorage = () => {
  try {
    if (typeof window === 'undefined' || !window.sessionStorage) return null
    return window.sessionStorage
  } catch (error) {
    return null
  }
}

export const saveUploadResults = (payload) => {
  const storage = getStorage()
  if (!storage) return false
  try {
    storage.setItem(STORAGE_KEY, JSON.stringify(payload))
    return true
  } catch (error) {
    return false
  }
}

export const loadUploadResults = () => {
  const storage = getStorage()
  if (!storage) return null
  try {
    const raw = storage.getItem(STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object') return null
    const results = Array.isArray(parsed.results) ? parsed.results : []
    const error = typeof parsed.error === 'string' ? parsed.error : ''
    if (!results.length && !error) return null
    return { results, error, at: typeof parsed.at === 'string' ? parsed.at : '' }
  } catch (error) {
    return null
  }
}

export const clearUploadResults = () => {
  const storage = getStorage()
  if (!storage) return false
  try {
    storage.removeItem(STORAGE_KEY)
    return true
  } catch (error) {
    return false
  }
}

export const UPLOAD_RESULTS_STORAGE_KEY = STORAGE_KEY
