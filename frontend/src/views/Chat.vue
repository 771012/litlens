<template>
  <div class="chat-page">
    <div class="page-header">
      <div class="page-header-bar"></div>
      <h2>{{ $t('chat.title') }}</h2>
    </div>
    <p class="desc">{{ $t('chat.desc') }}</p>

    <el-row :gutter="20">
      <!-- 左侧 -->
      <el-col :span="6">
        <el-card>
          <template #header>{{ $t('chat.sessionManage') }}</template>
          <el-button type="primary" @click="createNewSession" style="width: 100%">
            {{ $t('chat.newChat') }}
          </el-button>
          <el-divider />
          <div class="session-list" v-loading="sessionsLoading">
            <div
              v-for="s in sessions"
              :key="s.id"
              :class="['session-item', { active: s.id === sessionId }]"
            >
              <div class="session-main" @click="switchSession(s.id)">
                <el-input
                  v-if="editingSessionId === s.id"
                  v-model="editingTitle"
                  size="small"
                  class="session-rename-input"
                  @keyup.enter="handleSaveRename(s)"
                  @blur="handleSaveRename(s)"
                  @click.stop
                />
                <span
                  v-else
                  class="session-title"
                  @dblclick.stop="handleStartRename(s)"
                  :title="$t('chat.doubleClickRename')"
                >{{ s.title || s.id.substring(0, 8) }}</span>
                <span class="session-count">{{ s.message_count }}{{ $t('chat.messageCountUnit') }}</span>
              </div>
              <div class="session-actions">
                <el-button
                  size="small"
                  link
                  @click.stop="handleStartRename(s)"
                  :title="$t('chat.rename')"
                >
                  ✏️
                </el-button>
                <el-button
                  :type="s.is_favorite ? 'warning' : 'default'"
                  size="small"
                  link
                  @click.stop="handleToggleFavorite(s)"
                >
                  {{ s.is_favorite ? '⭐' : '☆' }}
                </el-button>
                <el-button
                  type="danger"
                  size="small"
                  link
                  @click.stop="handleDeleteSession(s)"
                >
                  🗑️
                </el-button>
              </div>
            </div>
          </div>
          <el-empty v-if="sessions.length === 0" :description="$t('chat.noSessions')" :image-size="40" />
        </el-card>
      </el-col>

      <!-- 右侧 -->
      <el-col :span="18">
        <el-card class="chat-card">
          <div class="messages" ref="messagesContainer">
            <div v-if="messages.length === 0" class="welcome">
              <h3>{{ $t('chat.quickTemplates') }}</h3>
              <el-row :gutter="12">
                <el-col :span="12" v-for="(tpl, idx) in templates" :key="idx">
                  <el-button
                    style="width: 100%; margin-bottom: 8px; text-align: left; white-space: normal; height: auto"
                    @click="sendTemplate(tpl)"
                  >
                    {{ tpl }}
                  </el-button>
                </el-col>
              </el-row>
            </div>

            <div
              v-for="(msg, idx) in messages"
              :key="msg.id || idx"
              :class="['message', msg.role]"
            >
              <div class="avatar">
                {{ msg.role === 'user' ? '👤' : '🤖' }}
              </div>
              <div v-if="msg.role === 'user'" class="content markdown-body" v-html="renderMarkdown(msg.content)" />
              <div v-else class="assistant-body">
                <span v-if="msg.ai_generated !== false" class="ai-badge">{{ $t('common.aiGenerated') }}</span>
                <div class="content markdown-body" v-html="renderMarkdown(msg.content)" />
                <ContentFeedback
                  v-if="msg.id"
                  module="chat"
                  :target-id="msg.id"
                />
              </div>
            </div>

            <div v-if="generating" class="message assistant">
              <div class="avatar">🤖</div>
              <div class="assistant-body">
                <span class="ai-badge">{{ $t('common.aiGenerated') }}</span>
                <div class="content streaming markdown-body" v-html="renderMarkdown(streamingText)" />
              </div>
            </div>
          </div>

          <div class="paper-attach-bar">
            <template v-if="contextPaperIds.length === 0">
              <el-button size="small" plain type="primary" class="attach-pick-btn" @click="pickerVisible = true">
                <el-icon style="margin-right: 4px"><Paperclip /></el-icon>
                {{ $t('chat.selectPaper') }}
              </el-button>
              <span class="attach-hint">{{ $t('chat.attachHint') }}</span>
            </template>
            <template v-else>
              <span class="attach-label">{{ $t('chat.attachLabel') }}</span>
              <div class="attach-chips-scroll">
                <el-tag
                  v-for="pid in contextPaperIds"
                  :key="pid"
                  closable
                  effect="plain"
                  size="small"
                  type="primary"
                  class="attach-chip"
                  @close="removePaper(pid)"
                >
                  <span class="attach-chip-text">{{ paperTitle(pid) }}</span>
                </el-tag>
              </div>
              <el-button size="small" text type="primary" class="attach-pick-btn" @click="pickerVisible = true">
                {{ $t('chat.addMore') }}
              </el-button>
              <span class="attach-count">{{ $t('chat.attachCount', { count: contextPaperIds.length, limit: paperLimit }) }}</span>
            </template>
          </div>
          <div class="input-area">
            <el-input
              v-model="inputMessage"
              :placeholder="$t('chat.inputPlaceholder')"
              @keyup.enter="sendMessage"
              :disabled="generating"
            >
              <template #append>
                <el-button
                  type="primary"
                  @click="sendMessage"
                  :loading="generating"
                >
                  {{ $t('chat.send') }}
                </el-button>
              </template>
            </el-input>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <PaperPickerDrawer
      :papers="papers"
      v-model="contextPaperIds"
      :limit="paperLimit"
      :visible="pickerVisible"
      @update:visible="pickerVisible = $event"
    />
  </div>
</template>

<script setup>
import { ref, onMounted, nextTick } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { marked } from 'marked'

marked.setOptions({ gfm: true, breaks: true })

import { libraryApi } from '../api/library'
import { chatApi } from '../api/chat'
import { authApi } from '../api/auth'
import { Paperclip } from '@element-plus/icons-vue'
import PaperPickerDrawer from '../components/PaperPickerDrawer.vue'
import ContentFeedback from '../components/ContentFeedback.vue'
import { useQuota } from '../composables/useQuota'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const papers = ref([])
const contextPaperIds = ref([])
const paperLimit = ref(3)
const pickerVisible = ref(false)
const sessionId = ref('')
const sessions = ref([])
const messages = ref([])
const inputMessage = ref('')
const generating = ref(false)
const streamingText = ref('')
const messagesContainer = ref(null)
const editingSessionId = ref('')
const editingTitle = ref('')
const { usage: quotaUsage, plan: quotaPlan, loadUsage, isExhausted, isNear } = useQuota()

const templates = [
  t('chat.tpl1'),
  t('chat.tpl2'),
  t('chat.tpl3'),
  t('chat.tpl4'),
]

const loadPapers = async () => {
  try {
    const result = await libraryApi.listPapers()
    papers.value = result.papers
  } catch (error) {
    console.error(error)
  }
}

const loadPaperLimit = async () => {
  try {
    await loadUsage()
    paperLimit.value = quotaUsage.value?.papers_per_chat?.limit || 3
  } catch (error) {
    console.error(error)
  }
}

const paperTitle = (pid) => {
  const paper = papers.value.find(function(p) { return p.id === pid })
  return paper ? paper.title : pid.substring(0, 8)
}

const removePaper = (pid) => {
  contextPaperIds.value = contextPaperIds.value.filter(function(id) { return id !== pid })
}

const sessionsLoading = ref(false)

const loadSessions = async () => {
  sessionsLoading.value = true
  try {
    const result = await chatApi.listSessions()
    sessions.value = result.sessions
  } catch {
    sessions.value = []
  } finally {
    sessionsLoading.value = false
  }
}

const createNewSession = async () => {
  try {
    const result = await chatApi.createSession()
    sessionId.value = result.session_id
    messages.value = []
    contextPaperIds.value = []
    await loadSessions()
  } catch (error) {
    ElMessage.error(t('chat.msgCreateFailed', { msg: error.message }))
  }
}

const switchSession = async (sid) => {
  sessionId.value = sid
  contextPaperIds.value = []
  try {
    const result = await chatApi.getHistory(sid)
    messages.value = result.messages
  } catch (error) {
    ElMessage.error(t('chat.msgLoadHistoryFailed', { msg: error.message }))
  }
}

const handleToggleFavorite = async (session) => {
  try {
    const result = await chatApi.toggleFavorite(session.id)
    session.is_favorite = result.is_favorite
    sessions.value.sort(function(a, b) {
      if (a.is_favorite === b.is_favorite) return 0
      return a.is_favorite ? -1 : 1
    })
    ElMessage.success(session.is_favorite ? t('chat.msgFavorited') : t('chat.msgUnfavorited'))
  } catch (error) {
    ElMessage.error(t('chat.msgOperationFailed', { msg: error.message }))
  }
}

const handleStartRename = (s) => {
  editingSessionId.value = s.id
  editingTitle.value = s.title || ''
  nextTick(() => {
    const inputs = document.querySelectorAll('.session-rename-input input')
    if (inputs.length > 0) {
      inputs[inputs.length - 1].focus()
      inputs[inputs.length - 1].select()
    }
  })
}

const handleSaveRename = async (s) => {
  const newTitle = editingTitle.value.trim()
  const sid = editingSessionId.value
  editingSessionId.value = ''
  if (!newTitle) return
  if (newTitle === s.title) return
  try {
    await chatApi.renameSession(sid, newTitle)
    s.title = newTitle
    ElMessage.success(t('chat.msgRenamed'))
  } catch (error) {
    ElMessage.error(t('chat.msgRenameFailed', { msg: error.message }))
  }
}

const handleDeleteSession = async (session) => {
  try {
    await ElMessageBox.confirm(
      t('chat.confirmDeleteSession'),
      t('chat.confirmDeleteTitle'),
      { type: 'warning', confirmButtonText: t('common.confirm'), cancelButtonText: t('common.cancel') }
    )
    await chatApi.deleteSession(session.id)
    sessions.value = sessions.value.filter(function(s) { return s.id !== session.id })
    if (session.id === sessionId.value) {
      if (sessions.value.length > 0) {
        await switchSession(sessions.value[0].id)
      } else {
        await createNewSession()
      }
    }
    ElMessage.success(t('chat.msgDeleted'))
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') {
      ElMessage.error(t('chat.msgDeleteFailed', { msg: error.message }))
    }
  }
}

const sendMessage = async () => {
  const msg = inputMessage.value.trim()
  if (!msg || generating.value) return

  if (isExhausted('chat_messages_per_day')) {
    ElMessage.error(t('chat.dailyLimit'))
    return
  }
  if (isNear('chat_messages_per_day')) {
    ElMessage.warning(t('chat.dailyNear'))
  }

  if (!sessionId.value) {
    await createNewSession()
  }

  messages.value.push({ role: 'user', content: msg })
  inputMessage.value = ''
  generating.value = true
  streamingText.value = ''

  var currentSession = sessions.value.find(function(s) { return s.id === sessionId.value })
  if (currentSession && currentSession.message_count === 0) {
    currentSession.title = msg.substring(0, 50)
  }
  if (currentSession) {
    currentSession.message_count += 1
  }

  try {
    const result = await chatApi.sendMessage(
      sessionId.value,
      contextPaperIds.value,
      msg,
      function(chunk, full) {
        streamingText.value = full
        scrollToBottom()
      }
    )
    messages.value.push({ role: 'assistant', content: result.content, id: result.messageId })
    if (currentSession) {
      currentSession.message_count += 1
    }
    if (result.notices && result.notices.length > 0) {
      for (var i = 0; i < result.notices.length; i++) {
        var notice = result.notices[i]
        if (notice.deleted) {
          messages.value.splice(0, notice.deleted)
          if (currentSession) {
            currentSession.message_count = Math.max(0, currentSession.message_count - notice.deleted)
          }
        }
        ElMessage.warning(notice.content || t('chat.historyPruned'))
      }
    }
  } catch (error) {
    messages.value.push({
      role: 'assistant',
      content: t('chat.replyFailed', { msg: error.message }),
    })
  } finally {
    generating.value = false
    streamingText.value = ''
    scrollToBottom()
  }
}

const sendTemplate = (tpl) => {
  inputMessage.value = tpl
  sendMessage()
}

const scrollToBottom = () => {
  nextTick(() => {
    if (messagesContainer.value) {
      messagesContainer.value.scrollTop = messagesContainer.value.scrollHeight
    }
  })
}

const renderMarkdown = (text) => {
  if (!text) return ''
  return marked.parse(text)
}

onMounted(async () => {
  await loadPapers()
  await loadPaperLimit()
  await loadSessions()
  if (sessions.value.length > 0) {
    await switchSession(sessions.value[0].id)
  } else {
    await createNewSession()
  }
})
</script>

<style scoped>
.chat-page {
  max-width: 1200px;
}

.page-header {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 6px;
}

.page-header-bar {
  width: 4px;
  height: 24px;
  background: var(--amber);
  border-radius: 2px;
  flex-shrink: 0;
}

.page-header h2 {
  font-family: 'Noto Serif SC', serif;
  font-size: 20px;
  font-weight: 700;
  color: var(--ink);
  margin: 0;
}

.desc {
  color: var(--slate);
  font-size: 13px;
  margin-bottom: 24px;
}

.session-list {
  max-height: 300px;
  overflow-y: auto;
}

.session-item {
  display: flex;
  align-items: center;
  padding: 6px 8px;
  border-radius: 6px;
  margin-bottom: 4px;
  cursor: pointer;
  transition: background 0.15s ease;
}

.session-item:hover {
  background: rgba(74, 111, 165, 0.04);
}

.session-item.active {
  background: rgba(74, 111, 165, 0.08);
}

.session-main {
  display: flex;
  align-items: center;
  flex: 1;
  min-width: 0;
  gap: 6px;
}

.session-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
  flex: 1;
  cursor: pointer;
}

.session-title:hover {
  text-decoration: underline;
  text-decoration-style: dashed;
  text-decoration-color: var(--mist);
}

.session-count {
  color: var(--slate);
  font-size: 11px;
  flex-shrink: 0;
}

.session-actions {
  display: flex;
  gap: 2px;
  flex-shrink: 0;
  margin-left: 4px;
}

.session-rename-input {
  flex: 1;
  min-width: 0;
}

.session-rename-input :deep(.el-input__wrapper) {
  padding: 0 6px;
  height: 26px;
  box-shadow: 0 0 0 1px var(--sapphire) inset;
}

.session-rename-input :deep(.el-input__inner) {
  font-size: 13px;
  height: 24px;
  line-height: 24px;
}

.session-actions .el-button {
  padding: 2px 4px;
  font-size: 14px;
}

.chat-card {
  height: calc(100vh - 200px);
  display: flex;
  flex-direction: column;
}

.messages {
  flex: 1;
  overflow-y: auto;
  padding: 16px;
  max-height: calc(100vh - 350px);
}

.welcome {
  text-align: center;
  padding: 40px 20px;
}

.message {
  display: flex;
  gap: 12px;
  margin-bottom: 16px;
}

.message.user {
  flex-direction: row-reverse;
}

.avatar {
  font-size: 24px;
  flex-shrink: 0;
}

.content {
  max-width: 70%;
  padding: 12px 16px;
  border-radius: 8px;
  line-height: 1.6;
}

.message.user .content {
  background: var(--sapphire);
  color: white;
}

.message.assistant .content {
  background: var(--cream);
}

.assistant-body {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  max-width: 70%;
}

.assistant-body .content {
  max-width: 100%;
}

.ai-badge {
  display: inline-block;
  font-size: 11px;
  line-height: 1;
  padding: 3px 8px;
  margin-bottom: 6px;
  border-radius: 4px;
  background: #eef2ff;
  color: #5b67d8;
  border: 1px solid #d9dfff;
}

.streaming {
  min-height: 40px;
}

.input-area {
  padding-top: 16px;
  border-top: 1px solid var(--mist);
}

.message .markdown-body :deep(h1),
.message .markdown-body :deep(h2),
.message .markdown-body :deep(h3),
.message .markdown-body :deep(h4),
.message .markdown-body :deep(h5),
.message .markdown-body :deep(h6) {
  margin-top: 16px;
  margin-bottom: 8px;
  font-weight: 600;
  line-height: 1.3;
}
.message .markdown-body :deep(h1) { font-size: 1.5em; }
.message .markdown-body :deep(h2) { font-size: 1.3em; }
.message .markdown-body :deep(h3) { font-size: 1.15em; }
.message .markdown-body :deep(h4) { font-size: 1.05em; }
.message .markdown-body :deep(p) {
  margin: 8px 0;
  line-height: 1.6;
}
.message .markdown-body :deep(ul),
.message .markdown-body :deep(ol) {
  padding-left: 24px;
  margin: 8px 0;
}
.message .markdown-body :deep(li) {
  margin: 4px 0;
  line-height: 1.6;
}
.message .markdown-body :deep(strong),
.message .markdown-body :deep(b) {
  font-weight: 600;
}
.message .markdown-body :deep(em),
.message .markdown-body :deep(i) {
  font-style: italic;
}
.message .markdown-body :deep(table) {
  border-collapse: collapse;
  width: 100%;
  margin: 12px 0;
  font-size: 0.9em;
  overflow-x: auto;
  display: block;
}
.message .markdown-body :deep(thead) {
  border-bottom: 2px solid var(--mist);
}
.message .markdown-body :deep(th) {
  background-color: var(--cream);
  font-weight: 600;
  text-align: left;
}
.message .markdown-body :deep(th),
.message .markdown-body :deep(td) {
  border: 1px solid var(--mist);
  padding: 8px 12px;
}
.message .markdown-body :deep(tr:nth-child(2n)) {
  background-color: var(--cream);
}
.message .markdown-body :deep(code) {
  background-color: var(--cream);
  padding: 2px 6px;
  border-radius: 3px;
  font-size: 0.85em;
  font-family: 'JetBrains Mono', 'Courier New', monospace;
}
.message .markdown-body :deep(pre) {
  background-color: var(--cream);
  padding: 12px;
  border-radius: 6px;
  overflow-x: auto;
  margin: 12px 0;
}
.message .markdown-body :deep(pre code) {
  background-color: transparent;
  padding: 0;
}
.message .markdown-body :deep(blockquote) {
  border-left: 4px solid var(--mist);
  padding-left: 16px;
  margin: 12px 0;
  color: var(--slate);
  font-style: italic;
}
.message .markdown-body :deep(a) {
  color: var(--sapphire);
  text-decoration: none;
}
.message .markdown-body :deep(a:hover) {
  text-decoration: underline;
}
.message .markdown-body :deep(hr) {
  border: none;
  border-top: 1px solid var(--mist);
  margin: 16px 0;
}

.message.user .markdown-body :deep(thead) {
  border-bottom-color: rgba(255,255,255,0.3);
}
.message.user .markdown-body :deep(th) {
  background-color: rgba(255,255,255,0.15);
}
.message.user .markdown-body :deep(th),
.message.user .markdown-body :deep(td) {
  border-color: rgba(255,255,255,0.3);
}
.message.user .markdown-body :deep(tr:nth-child(2n)) {
  background-color: rgba(255,255,255,0.08);
}
.message.user .markdown-body :deep(code) {
  background-color: rgba(255,255,255,0.2);
}
.message.user .markdown-body :deep(pre) {
  background-color: rgba(255,255,255,0.1);
}
.message.user .markdown-body :deep(blockquote) {
  border-left-color: rgba(255,255,255,0.3);
  color: rgba(255,255,255,0.8);
}
.message.user .markdown-body :deep(a) {
  color: #79bbff;
}
.message.user .markdown-body :deep(hr) {
  border-top-color: rgba(255,255,255,0.3);
}
.paper-attach-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 2px 0;
  min-height: 34px;
}

.attach-hint {
  font-size: 12px;
  color: var(--slate);
  flex-shrink: 0;
}

.attach-label {
  font-size: 12px;
  color: var(--slate);
  flex-shrink: 0;
}

.attach-chips-scroll {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: 1;
  min-width: 0;
  flex-wrap: nowrap;
  overflow-x: auto;
  overflow-y: hidden;
  padding-bottom: 2px;
}

.attach-chips-scroll::-webkit-scrollbar {
  height: 4px;
}

.attach-chips-scroll::-webkit-scrollbar-thumb {
  background: var(--mist);
  border-radius: 2px;
}

.attach-chip {
  flex-shrink: 0;
  max-width: 220px;
}

.attach-chip-text {
  display: block;
  max-width: 170px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.attach-pick-btn {
  flex-shrink: 0;
}

.attach-count {
  font-size: 12px;
  color: var(--slate);
  flex-shrink: 0;
  white-space: nowrap;
}
</style>
