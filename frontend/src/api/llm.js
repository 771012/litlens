import api from './index'

export const llmApi = {
  // 用当前请求头里的配置发一次最小请求，验证 key / base_url / model
  async test() {
    return api.post('/llm/test')
  },
}

export default llmApi
