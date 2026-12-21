// 用户自带 LLM 配置（BYOK）的本地存取。
//
// 安全说明：配置只存在浏览器 localStorage，随每个请求以 X-LLM-* 请求头发送，
// 后端不落库。代价是 localStorage 对 XSS 暴露——所以在界面上明确告知用户
// 「用一个可以随时吊销的 key」，并建议设置额度上限。

export const LLM_CONFIG_KEY = 'llm_config'

export const LLM_PRESETS = [
  {
    key: 'dashscope',
    label: '阿里云百炼（通义千问）',
    baseUrl: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    model: 'qwen-plus',
    embeddingModel: 'text-embedding-v3',
  },
  {
    key: 'deepseek',
    label: 'DeepSeek',
    baseUrl: 'https://api.deepseek.com/v1',
    model: 'deepseek-chat',
    // DeepSeek 暂不提供 embedding 接口：留空会回退服务端配置
    embeddingModel: '',
  },
  {
    key: 'moonshot',
    label: 'Moonshot（Kimi）',
    baseUrl: 'https://api.moonshot.cn/v1',
    model: 'moonshot-v1-8k',
    embeddingModel: '',
  },
  {
    key: 'openai',
    label: 'OpenAI',
    baseUrl: 'https://api.openai.com/v1',
    model: 'gpt-4o-mini',
    embeddingModel: 'text-embedding-3-small',
  },
  {
    key: 'custom',
    label: '自定义（OpenAI 兼容接口）',
    baseUrl: '',
    model: '',
    embeddingModel: '',
  },
]

export function getLlmConfig() {
  try {
    const raw = localStorage.getItem(LLM_CONFIG_KEY)
    if (!raw) return null
    const cfg = JSON.parse(raw)
    if (!cfg || !cfg.apiKey || !cfg.baseUrl) return null
    return cfg
  } catch (e) {
    return null
  }
}

export function saveLlmConfig(config) {
  const payload = {
    baseUrl: (config.baseUrl || '').trim(),
    apiKey: (config.apiKey || '').trim(),
    model: (config.model || '').trim(),
    embeddingModel: (config.embeddingModel || '').trim(),
  }
  localStorage.setItem(LLM_CONFIG_KEY, JSON.stringify(payload))
  return payload
}

export function clearLlmConfig() {
  localStorage.removeItem(LLM_CONFIG_KEY)
}

export function hasLlmConfig() {
  return getLlmConfig() !== null
}

// 向量模型是上传的前置条件：没填它就无法建立检索索引
export function isEmbeddingReady() {
  const cfg = getLlmConfig()
  return !!(cfg && cfg.embeddingModel)
}
