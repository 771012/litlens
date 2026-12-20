<template>
  <div class="policy-page">
    <div class="policy-card">
      <div class="policy-topbar">
        <button class="policy-back" @click="goBack">← {{ $t('policy.backToLogin') }}</button>
      </div>
      <h1 class="policy-title">{{ title }}</h1>
      <p class="policy-updated">{{ updated }}</p>

      <section v-for="(section, index) in sections" :key="index" class="policy-section">
        <h2>{{ section.heading }}</h2>
        <p v-for="(paragraph, pIndex) in section.paragraphs" :key="pIndex">{{ paragraph }}</p>
      </section>

      <p class="policy-contact">{{ $t('policy.contactNote') }}</p>
    </div>
    <SiteFooter />
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import SiteFooter from '../components/SiteFooter.vue'

const route = useRoute()
const router = useRouter()
const { t, tm } = useI18n()

const policyKey = computed(() => route.meta.policyKey || 'terms')
const title = computed(() => t(`policy.${policyKey.value}.title`))
const updated = computed(() => t(`policy.${policyKey.value}.updated`))
const sections = computed(() => tm(`policy.${policyKey.value}.sections`))

const goBack = () => {
  if (window.history.length > 1) {
    router.back()
  } else {
    router.push('/login')
  }
}
</script>

<style scoped>
.policy-page {
  min-height: 100vh;
  background: var(--warm-bg);
  padding: 32px 20px 48px;
}

.policy-card {
  max-width: 760px;
  margin: 0 auto;
  background: #fff;
  border: 1px solid var(--mist);
  border-radius: 10px;
  padding: 32px 40px 28px;
  box-shadow: 0 1px 3px rgba(26, 28, 36, 0.04);
}

.policy-topbar {
  margin-bottom: 16px;
}

.policy-back {
  border: none;
  background: none;
  padding: 0;
  color: var(--slate);
  font-size: 13px;
  cursor: pointer;
}

.policy-back:hover {
  color: var(--sapphire);
}

.policy-title {
  font-family: 'Noto Serif SC', serif;
  font-size: 26px;
  font-weight: 700;
  color: var(--ink);
  margin: 0 0 8px;
}

.policy-updated {
  font-size: 12px;
  color: #8B8E98;
  margin: 0 0 24px;
}

.policy-section {
  margin-bottom: 24px;
}

.policy-section h2 {
  font-family: 'Noto Serif SC', serif;
  font-size: 16px;
  font-weight: 600;
  color: var(--ink);
  margin: 0 0 8px;
}

.policy-section p {
  font-size: 14px;
  line-height: 1.8;
  color: var(--slate);
  margin: 0 0 8px;
}

.policy-contact {
  font-size: 13px;
  color: var(--slate);
  border-top: 1px solid var(--mist);
  padding-top: 16px;
  margin-top: 8px;
}

@media (max-width: 640px) {
  .policy-card {
    padding: 24px 20px;
  }
}
</style>
