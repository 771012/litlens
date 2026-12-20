import api from './index'
import { authApi } from './auth'
import { getLocale } from '../i18n'

export const chatApi = {
  async listSessions() {
    return api.get('/chat/sessions')
  },

  async getHistory(sessionId) {
    return api.get('/chat/sessions/' + sessionId)
  },

  async createSession() {
    return api.post('/chat/sessions/new')
  },

  async toggleFavorite(sessionId) {
    return api.patch('/chat/sessions/' + sessionId + '/favorite')
  },

  async deleteSession(sessionId) {
    return api.delete('/chat/sessions/' + sessionId)
  },

  async renameSession(sessionId, title) {
    return api.patch('/chat/sessions/' + sessionId + '/rename', { title: title })
  },

  async sendMessage(sessionId, paperIds, message, onChunk) {
    var response = await fetch('/api/chat/send', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Accept-Language': getLocale() === 'zh' ? 'zh-CN' : 'en',
        'Authorization': 'Bearer ' + (authApi.getToken() || ''),
      },
      body: JSON.stringify({
        session_id: sessionId,
        paper_ids: paperIds,
        message: message,
      }),
    })

    var reader = response.body.getReader()
    var decoder = new TextDecoder()
    var fullResponse = ''
    var messageId = null
    var buffer = ''
    var notices = []

    while (true) {
      var result = await reader.read()
      if (result.done) break

      buffer += decoder.decode(result.value, { stream: true })

      var events = buffer.split('\n\n')
      buffer = events.pop() || ''

      for (var i = 0; i < events.length; i++) {
        var event = events[i].trim()
        if (!event.startsWith('data: ')) continue

        var jsonStr = event.slice(6)
        try {
          var data = JSON.parse(jsonStr)
          if (data.type === 'chunk') {
            fullResponse += data.content
            if (onChunk) onChunk(data.content, fullResponse)
          } else if (data.type === 'error') {
            throw new Error(data.content)
          } else if (data.type === 'notice') {
            notices.push(data)
          } else if (data.type === 'done') {
            messageId = data.message_id || null
            break
          }
        } catch (parseErr) {
          if (parseErr.message && !parseErr.message.includes('JSON')) {
            throw parseErr
          }
        }
      }
    }

    return { content: fullResponse, messageId, notices }
  },
}
