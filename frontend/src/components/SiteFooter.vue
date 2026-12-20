<template>
  <footer class="site-footer">
    <div class="footer-inner">
      <span class="footer-copy">{{ $t('footer.copyright', { year: currentYear }) }}</span>
      <span class="footer-sep">·</span>
      <span class="footer-links">
        <router-link to="/terms">{{ $t('footer.terms') }}</router-link>
        <router-link to="/privacy">{{ $t('footer.privacy') }}</router-link>
        <router-link to="/disclaimer">{{ $t('footer.disclaimer') }}</router-link>
      </span>
      <span v-if="icpNumber" class="footer-icp">
        <a :href="icpUrl" target="_blank" rel="noopener noreferrer">{{ $t('footer.icpLabel') }}{{ icpNumber }}</a>
      </span>
      <span v-if="gonganNumber" class="footer-icp">
        <a :href="gonganUrl" target="_blank" rel="noopener noreferrer">{{ $t('footer.gonganLabel') }}{{ gonganNumber }}</a>
      </span>
      <span v-if="contactEmail" class="footer-icp">
        <a :href="'mailto:' + contactEmail">{{ contactEmail }}</a>
      </span>
    </div>
  </footer>
</template>

<script setup>
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const currentYear = new Date().getFullYear()

const icpUrl = 'https://beian.miit.gov.cn/'
const gonganUrl = 'https://beian.mps.gov.cn/'
const icpNumber = computed(() => t('footer.icpNumber'))
const gonganNumber = computed(() => t('footer.gonganNumber'))
const contactEmail = computed(() => t('footer.contactEmail'))
</script>

<style scoped>
.site-footer {
  flex-shrink: 0;
  border-top: 1px solid var(--mist);
  background: var(--cream);
  color: var(--slate);
  font-size: 12px;
  line-height: 1.6;
}

.footer-inner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  padding: 10px 32px;
}

.footer-sep {
  opacity: 0.5;
}

.footer-links {
  display: inline-flex;
  gap: 14px;
}

.footer-links a {
  color: var(--slate);
  text-decoration: none;
  transition: color 0.15s ease;
}

.footer-links a:hover {
  color: var(--sapphire);
  text-decoration: underline;
}

.footer-icp a {
  color: #8B8E98;
  text-decoration: none;
  transition: color 0.15s ease;
}

.footer-icp a:hover {
  color: var(--sapphire);
  text-decoration: underline;
}
</style>
