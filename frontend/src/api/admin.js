import api from './index'

export const adminApi = {
  async getDashboard() {
    return api.get('/admin/dashboard')
  },

  async getUsers(keyword = '') {
    const params = keyword ? `?keyword=${encodeURIComponent(keyword)}` : ''
    return api.get(`/admin/users${params}`)
  },

  async updateUser(userId, data) {
    return api.put(`/admin/users/${userId}`, data)
  },

  async deleteUser(userId) {
    return api.delete(`/admin/users/${userId}`)
  },

  async getPapers(keyword = '') {
    const params = keyword ? `?keyword=${encodeURIComponent(keyword)}` : ''
    return api.get(`/admin/papers${params}`)
  },

  async deletePaper(paperId) {
    return api.delete(`/admin/papers/${paperId}`)
  },

  async listPlanRequests(status = '') {
    const params = status ? `?status=${encodeURIComponent(status)}` : ''
    return api.get(`/admin/plan-requests${params}`)
  },

  async handlePlanRequest(requestId, status) {
    return api.post(`/admin/plan-requests/${requestId}/handle`, { status })
  },

  async getRefunds(params = {}) {
    return api.get('/admin/refunds', { params })
  },

  async getMonitorOverview(days = 1) {
    return api.get('/admin/monitor/overview', { params: { days } })
  },

  async getMonitorTrend(days = 14, flows = '') {
    return api.get('/admin/monitor/trend', { params: { days, flows } })
  },

  async getMonitorEvents(params = {}) {
    return api.get('/admin/monitor/events', { params })
  },

  async getMonitorLlm(days = 7) {
    return api.get('/admin/monitor/llm', { params: { days } })
  },

  async getContentFeedback(params = {}) {
    return api.get('/admin/content-feedback', { params })
  },

  async getContentFeedbackStats() {
    return api.get('/admin/content-feedback/stats')
  },
}
