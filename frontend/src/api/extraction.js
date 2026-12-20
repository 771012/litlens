import api from './index'

export const extractionApi = {
  async getResult(paperId) {
    return api.get('/extraction/' + paperId)
  },

    async extract(paperId, templateId = null) {
    const body = templateId ? { template_id: templateId } : null
    return api.post('/extraction/' + paperId + '/extract', body, {
      timeout: 600000,
    })
  },

  async listTemplates() {
    return api.get('/extraction/templates')
  },

  async getTemplate(templateId) {
    return api.get('/extraction/templates/' + templateId)
  },

  async createTemplate(data) {
    return api.post('/extraction/templates', data)
  },

  async updateTemplate(templateId, data) {
    return api.put('/extraction/templates/' + templateId, data)
  },

  async deleteTemplate(templateId) {
    return api.delete('/extraction/templates/' + templateId)
  },

  async saveEdit(paperId, data) {
    return api.put('/extraction/' + paperId, { data })
  },

  async clearEdit(paperId) {
    return api.delete('/extraction/' + paperId)
  },
}
