<template>
  <div class="login-page">
    <div class="login-layout">
      <!-- Left: Brand panel -->
      <div class="brand-panel">
        <div class="brand-accent"></div>
        <div class="brand-content">
          <h1 class="brand-title">{{ $t('login.brandTitle1') }}<br />{{ $t('login.brandTitle2') }}</h1>
          <p class="brand-desc">
            {{ $t('login.brandDesc1') }}<br />{{ $t('login.brandDesc2') }}
          </p>
          <div class="brand-features">
            <div class="feature-item">
              <span class="feature-dot"></span>
              <span>{{ $t('login.feature1') }}</span>
            </div>
            <div class="feature-item">
              <span class="feature-dot"></span>
              <span>{{ $t('login.feature2') }}</span>
            </div>
            <div class="feature-item">
              <span class="feature-dot"></span>
              <span>{{ $t('login.feature3') }}</span>
            </div>
          </div>
        </div>
      </div>

      <!-- Right: Form panel -->
      <div class="form-panel">
        <div class="form-container">
          <div class="form-header">
            <h2>{{ mode === 'login' ? $t('login.welcomeBack') : (mode === 'register' ? $t('login.createAccount') : $t('login.forgotTitle')) }}</h2>
            <p>{{ mode === 'login' ? $t('login.loginSubtitle') : (mode === 'register' ? $t('login.registerSubtitle') : $t('login.forgotSubtitle')) }}</p>
          </div>

          <!-- 登录表单 -->
          <el-form
            v-if="mode === 'login'"
            :model="loginForm"
            @submit.prevent="handleLogin"
            label-position="top"
            size="large"
          >
            <el-form-item :label="$t('login.username')">
              <el-input
                v-model="loginForm.username"
                :placeholder="$t('login.usernamePlaceholder')"
                prefix-icon="User"
                @keyup.enter="handleLogin"
              />
            </el-form-item>
            <el-form-item :label="$t('login.password')">
              <el-input
                v-model="loginForm.password"
                type="password"
                :placeholder="$t('login.passwordPlaceholder')"
                prefix-icon="Lock"
                show-password
                @keyup.enter="handleLogin"
              />
            </el-form-item>
            <el-form-item>
              <div class="forgot-row">
                <el-link type="primary" class="forgot-link" @click="mode = 'forgot'">{{ $t('login.forgotPassword') }}</el-link>
              </div>
            </el-form-item>
            <el-form-item>
              <el-button
                type="primary"
                :loading="loading"
                @click="handleLogin"
                style="width: 100%"
              >
                {{ $t('login.loginButton') }}
              </el-button>
            </el-form-item>
            <div class="switch-mode">
              {{ $t('login.noAccount') }}
              <el-link type="primary" @click="mode = 'register'">{{ $t('login.goRegister') }}</el-link>
            </div>
          </el-form>

          <!-- 注册表单 -->
          <el-form
            v-if="mode === 'register'"
            :model="registerForm"
            @submit.prevent="handleRegister"
            label-position="top"
            size="large"
          >
            <el-form-item :label="$t('login.username')">
              <el-input
                v-model="registerForm.username"
                :placeholder="$t('login.usernameRegisterPlaceholder')"
                prefix-icon="User"
              />
            </el-form-item>
            <el-form-item :label="$t('login.email')">
              <el-input
                v-model="registerForm.email"
                :placeholder="$t('login.emailPlaceholder')"
                prefix-icon="Message"
              />
            </el-form-item>
            <el-form-item :label="$t('login.emailCode')">
              <div style="display: flex; gap: 12px; width: 100%">
                <el-input
                  v-model="registerForm.verificationCode"
                  :placeholder="$t('login.codePlaceholder')"
                  prefix-icon="Key"
                  maxlength="6"
                  style="flex: 1"
                  @keyup.enter="handleRegister"
                />
                <el-button
                  :loading="codeSending"
                  :disabled="codeCooldown > 0"
                  @click="handleSendCode"
                  style="min-width: 110px"
                >
                  {{ codeCooldown > 0 ? $t('login.resendIn', { count: codeCooldown }) : $t('login.sendCode') }}
                </el-button>
              </div>
            </el-form-item>
            <el-form-item :label="$t('login.password')">
              <el-input
                v-model="registerForm.password"
                type="password"
                :placeholder="$t('login.passwordRegisterPlaceholder')"
                prefix-icon="Lock"
                show-password
              />
            </el-form-item>
            <el-form-item :label="$t('login.confirmPassword')">
              <el-input
                v-model="registerForm.confirmPassword"
                type="password"
                :placeholder="$t('login.confirmPasswordPlaceholder')"
                prefix-icon="Lock"
                show-password
                @keyup.enter="handleRegister"
              />
            </el-form-item>
            <el-form-item class="agree-item">
              <el-checkbox v-model="registerForm.agreed">
                {{ $t('login.agreePrefix') }}
                <router-link to="/terms" class="policy-link" @click.stop>{{ $t('login.termsDoc') }}</router-link>
                {{ $t('login.agreeAnd') }}
                <router-link to="/privacy" class="policy-link" @click.stop>{{ $t('login.privacyDoc') }}</router-link>
              </el-checkbox>
            </el-form-item>
            <el-form-item>
              <el-button
                type="primary"
                :loading="loading"
                @click="handleRegister"
                style="width: 100%"
              >
                {{ $t('login.registerButton') }}
              </el-button>
            </el-form-item>
            <div class="switch-mode">
              {{ $t('login.hasAccount') }}
              <el-link type="primary" @click="mode = 'login'">{{ $t('login.goLogin') }}</el-link>
            </div>
          </el-form>

          <!-- 忘记密码表单 -->
          <el-form
            v-if="mode === 'forgot'"
            :model="forgotForm"
            @submit.prevent="handleForgotReset"
            label-position="top"
            size="large"
          >
            <el-form-item :label="$t('login.email')">
              <el-input
                v-model="forgotForm.email"
                :placeholder="$t('login.emailPlaceholder')"
                prefix-icon="Message"
              />
            </el-form-item>
            <el-form-item :label="$t('login.emailCode')">
              <div style="display: flex; gap: 12px; width: 100%">
                <el-input
                  v-model="forgotForm.verificationCode"
                  :placeholder="$t('login.codePlaceholder')"
                  prefix-icon="Key"
                  maxlength="6"
                  style="flex: 1"
                  @keyup.enter="handleForgotReset"
                />
                <el-button
                  :loading="codeSending"
                  :disabled="codeCooldown > 0"
                  @click="handleForgotSendCode"
                  style="min-width: 110px"
                >
                  {{ codeCooldown > 0 ? $t('login.resendIn', { count: codeCooldown }) : $t('login.sendCode') }}
                </el-button>
              </div>
            </el-form-item>
            <el-form-item :label="$t('login.newPassword')">
              <el-input
                v-model="forgotForm.newPassword"
                type="password"
                :placeholder="$t('login.newPasswordPlaceholder')"
                prefix-icon="Lock"
                show-password
              />
            </el-form-item>
            <el-form-item :label="$t('login.confirmPassword')">
              <el-input
                v-model="forgotForm.confirmPassword"
                type="password"
                :placeholder="$t('login.confirmPasswordPlaceholder')"
                prefix-icon="Lock"
                show-password
                @keyup.enter="handleForgotReset"
              />
            </el-form-item>
            <el-form-item>
              <el-button
                type="primary"
                :loading="loading"
                @click="handleForgotReset"
                style="width: 100%"
              >
                {{ $t('login.resetPasswordButton') }}
              </el-button>
            </el-form-item>
            <div class="switch-mode">
              <el-link type="primary" @click="mode = 'login'">{{ $t('login.backToLogin') }}</el-link>
            </div>
          </el-form>
        </div>
      </div>
    </div>
    <SiteFooter />
  </div>
</template>

<script setup>
import { ref, reactive, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { authApi } from '../api/auth'
import SiteFooter from '../components/SiteFooter.vue'
import { useI18n } from 'vue-i18n'

const router = useRouter()
const { t } = useI18n()
const mode = ref('login')
const loading = ref(false)

const loginForm = reactive({
  username: '',
  password: '',
})

const registerForm = reactive({
  username: '',
  email: '',
  password: '',
  confirmPassword: '',
  verificationCode: '',
  agreed: false,
})

const forgotForm = reactive({
  email: '',
  verificationCode: '',
  newPassword: '',
  confirmPassword: '',
})

const codeSending = ref(false)
const codeCooldown = ref(0)
let cooldownTimer = null

const startCodeCooldown = () => {
  if (cooldownTimer) {
    clearInterval(cooldownTimer)
    cooldownTimer = null
  }
  codeCooldown.value = 60
  cooldownTimer = setInterval(() => {
    codeCooldown.value--
    if (codeCooldown.value <= 0) {
      clearInterval(cooldownTimer)
      cooldownTimer = null
    }
  }, 1000)
}

const handleSendCode = async () => {
  if (!registerForm.email) {
    ElMessage.warning(t('login.msgEmailFirst'))
    return
  }
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(registerForm.email)) {
    ElMessage.warning(t('login.msgEmailFormat'))
    return
  }
  codeSending.value = true
  try {
    await authApi.sendVerificationCode(registerForm.email)
    ElMessage.success(t('login.msgCodeSent'))
    startCodeCooldown()
  } catch (error) {
    ElMessage.error(error.message || t('login.msgCodeSendFailed'))
  } finally {
    codeSending.value = false
  }
}

const handleLogin = async () => {
  if (!loginForm.username || !loginForm.password) {
    ElMessage.warning(t('login.msgEnterCredentials'))
    return
  }
  loading.value = true
  try {
    await authApi.login(loginForm.username, loginForm.password)
    ElMessage.success(t('login.msgLoginSuccess'))
    router.push('/library')
  } catch (error) {
    ElMessage.error(error.message || t('login.msgLoginFailed'))
  } finally {
    loading.value = false
  }
}

const handleRegister = async () => {
  if (!registerForm.username || !registerForm.email || !registerForm.password || !registerForm.verificationCode) {
    ElMessage.warning(t('login.msgFillAll'))
    return
  }
  
  // 用户名格式验证
  if (!/^[a-zA-Z0-9_]+$/.test(registerForm.username)) {
    ElMessage.warning(t('login.msgUsernameFormat'))
    return
  }
  if (registerForm.username.length < 3 || registerForm.username.length > 30) {
    ElMessage.warning(t('login.msgUsernameLength'))
    return
  }
  
  // 密码安全性验证
  if (registerForm.password.length < 6) {
    ElMessage.warning(t('login.msgPasswordMin'))
    return
  }
  
  let complexity = 0
  if (/[a-z]/.test(registerForm.password)) complexity++  // 小写字母
  if (/[A-Z]/.test(registerForm.password)) complexity++  // 大写字母
  if (/[0-9]/.test(registerForm.password)) complexity++  // 数字
  if (/[^a-zA-Z0-9]/.test(registerForm.password)) complexity++  // 特殊字符
  
  if (complexity < 2) {
    ElMessage.warning(t('login.msgPasswordComplexity'))
    return
  }
  
  if (registerForm.password !== registerForm.confirmPassword) {
    ElMessage.warning(t('login.msgPasswordMismatch'))
    return
  }

  if (!registerForm.agreed) {
    ElMessage.warning(t('login.msgAgreeRequired'))
    return
  }
  
  loading.value = true
  if (!registerForm.verificationCode) {
    ElMessage.warning(t('login.msgEnterCode'))
    return
  }
  try {
    await authApi.register(
      registerForm.username,
      registerForm.email,
      registerForm.password,
      registerForm.verificationCode
    )
    ElMessage.success(t('login.msgRegisterSuccess'))
    router.push('/library')
  } catch (error) {
    const msg = typeof error === 'string' ? error : (error.message || t('login.msgRegisterFailed'))
    ElMessage.error(msg)
  } finally {
    loading.value = false
  }
}

const handleForgotSendCode = async () => {
  if (!forgotForm.email) {
    ElMessage.warning(t('login.msgEmailFirst'))
    return
  }
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(forgotForm.email)) {
    ElMessage.warning(t('login.msgEmailFormat'))
    return
  }
  codeSending.value = true
  try {
    await authApi.sendForgotPasswordCode(forgotForm.email)
    ElMessage.success(t('login.msgCodeSent'))
    startCodeCooldown()
  } catch (error) {
    ElMessage.error(error.message || t('login.msgCodeSendFailed'))
  } finally {
    codeSending.value = false
  }
}

const handleForgotReset = async () => {
  if (!forgotForm.email || !forgotForm.verificationCode || !forgotForm.newPassword || !forgotForm.confirmPassword) {
    ElMessage.warning(t('login.msgFillAll'))
    return
  }
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(forgotForm.email)) {
    ElMessage.warning(t('login.msgEmailFormat'))
    return
  }
  if (forgotForm.newPassword.length < 6) {
    ElMessage.warning(t('login.msgPasswordMin'))
    return
  }
  let complexity = 0
  if (/[a-z]/.test(forgotForm.newPassword)) complexity++
  if (/[A-Z]/.test(forgotForm.newPassword)) complexity++
  if (/[0-9]/.test(forgotForm.newPassword)) complexity++
  if (/[^a-zA-Z0-9]/.test(forgotForm.newPassword)) complexity++
  if (complexity < 2) {
    ElMessage.warning(t('login.msgPasswordComplexity'))
    return
  }
  if (forgotForm.newPassword !== forgotForm.confirmPassword) {
    ElMessage.warning(t('login.msgPasswordMismatch'))
    return
  }
  loading.value = true
  try {
    await authApi.resetPassword(forgotForm.email, forgotForm.verificationCode, forgotForm.newPassword)
    ElMessage.success(t('login.msgResetSuccess'))
    mode.value = 'login'
    loginForm.username = ''
    loginForm.password = ''
    forgotForm.email = ''
    forgotForm.verificationCode = ''
    forgotForm.newPassword = ''
    forgotForm.confirmPassword = ''
  } catch (error) {
    const msg = typeof error === 'string' ? error : (error.message || t('login.msgResetFailed'))
    ElMessage.error(msg)
  } finally {
    loading.value = false
  }
}

onUnmounted(() => {
  if (cooldownTimer) {
    clearInterval(cooldownTimer)
    cooldownTimer = null
  }
})
</script>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  background: var(--warm-bg);
}

.login-layout {
  display: flex;
  flex: 1;
}

.agree-item {
  margin-bottom: 4px;
}

.policy-link {
  color: var(--sapphire);
  text-decoration: none;
}

.policy-link:hover {
  text-decoration: underline;
}

/* Brand Panel */
.brand-panel {
  width: 45%;
  background: var(--ink);
  display: flex;
  flex-direction: column;
  position: relative;
  overflow: hidden;
}

.brand-accent {
  position: absolute;
  top: 48px;
  left: 48px;
  width: 4px;
  height: 56px;
  background: var(--amber);
  border-radius: 2px;
}

.brand-content {
  padding: 48px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  flex: 1;
}

.brand-title {
  font-family: 'Noto Serif SC', serif;
  font-size: 42px;
  font-weight: 700;
  color: #F0EEEA;
  line-height: 1.3;
  margin: 60px 0 20px;
  letter-spacing: 0.02em;
}

.brand-desc {
  color: #8B8E98;
  font-size: 14px;
  line-height: 1.8;
  margin-bottom: 40px;
  max-width: 360px;
}

.brand-features {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.feature-item {
  display: flex;
  align-items: center;
  gap: 10px;
  color: #6B6E78;
  font-size: 13px;
}

.feature-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--amber);
  opacity: 0.7;
  flex-shrink: 0;
}

/* Form Panel */
.form-panel {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 40px;
}

.form-container {
  width: 100%;
  max-width: 400px;
}

.form-header {
  margin-bottom: 32px;
}

.form-header h2 {
  font-family: 'Noto Serif SC', serif;
  font-size: 24px;
  font-weight: 700;
  color: var(--ink);
  margin: 0 0 8px;
}

.form-header p {
  color: var(--slate);
  font-size: 14px;
  margin: 0;
}

.switch-mode {
  text-align: center;
  color: var(--slate);
  font-size: 14px;
  margin-top: 8px;
}

.forgot-row {
  width: 100%;
  display: flex;
  justify-content: flex-end;
}

.forgot-link {
  font-size: 13px;
}

/* Responsive */
@media (max-width: 900px) {
  .login-layout {
    flex-direction: column;
  }
  .brand-panel {
    width: 100%;
    min-height: auto;
  }
  .brand-content {
    padding: 32px;
  }
  .brand-title {
    font-size: 32px;
    margin-top: 48px;
    margin-bottom: 12px;
  }
  .brand-desc {
    margin-bottom: 24px;
  }
  .brand-features {
    display: none;
  }
}
</style>