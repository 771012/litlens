import api from './index'

export const contentFeedbackApi = {
  async submit(module, targetId, reaction, feedbackText = '') {
    return api.post('/content-feedback', {
      module,
      target_id: String(targetId),
      reaction,
      feedback_text: feedbackText,
    })
  },

  async get(module, targetId) {
    return api.get('/content-feedback', {
      params: { module, target_id: String(targetId) },
    })
  },

  async remove(module, targetId) {
    return api.delete('/content-feedback', {
      params: { module, target_id: String(targetId) },
    })
  },
}
