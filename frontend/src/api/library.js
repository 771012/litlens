import api from './index'

export const libraryApi = {
  async listPapers(search, category) {
    const params = {}
    if (search) params.search = search
    if (category && category !== '全部') params.category = category
    return api.get('/library/papers', { params })
  },

  async uploadPapers(files) {
    const formData = new FormData()
    files.forEach(function(file) { formData.append('files', file) })
    return api.post('/library/upload', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },

  async updateCategory(paperId, category) {
    return api.put('/library/papers/' + paperId + '/category', { category })
  },

  async updatePaper(paperId, data) {
    return api.put('/library/papers/' + paperId, data)
  },

  async deletePaper(paperId) {
    return api.delete('/library/papers/' + paperId)
  },
}
