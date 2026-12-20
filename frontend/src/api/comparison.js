import api from './index'

export const comparisonApi = {
  async compare(paperIds) {
    return api.post('/comparison/compare', { paper_ids: paperIds }, {
      timeout: 900000, // 需大于后端 COMPARISON_TOTAL_TIMEOUT_SECONDS（默认 780s），让后端先返回明确超时错误
    })
  },

  async listHistory() {
    return api.get('/comparison/history')
  },

  async getById(id) {
    return api.get('/comparison/' + id)
  },

  async updateReport(id, report) {
    return api.put('/comparison/' + id, { report })
  },

  async delete(id) {
    return api.delete('/comparison/' + id)
  },
}
