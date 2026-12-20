<template>
  <el-drawer
    :model-value="visible"
    :title="$t('paperPicker.title')"
    direction="rtl"
    size="520px"
    @update:model-value="onClose"
  >
    <div class="picker-toolbar">
      <el-input
        v-model="searchQuery"
        :placeholder="$t('paperPicker.searchPlaceholder')"
        clearable
        :prefix-icon="Search"
      />
      <el-select v-model="categoryFilter" :placeholder="$t('paperPicker.categoryFilterPlaceholder')" style="width: 140px">
        <el-option :label="$t('paperPicker.categoryAll')" value="" />
        <el-option :label="$t('paperPicker.categoryNone')" value="__none__" />
        <el-option v-for="cat in categoryList" :key="cat" :label="cat" :value="cat" />
      </el-select>
    </div>

    <div class="picker-summary">
      <el-checkbox
        :model-value="selectAll"
        :indeterminate="isIndeterminate"
        @change="handleSelectAll"
      >
        {{ $t('paperPicker.selectAll') }}
      </el-checkbox>
      <span class="picker-count">{{ $t('paperPicker.countLabel', { count: modelValue.length, limit }) }}</span>
    </div>

    <div v-if="filteredPapers.length" class="picker-list">
      <div
        v-for="paper in filteredPapers"
        :key="paper.id"
        class="picker-row"
        :class="{ selected: isSelected(paper.id), disabled: isDisabled(paper.id) }"
        @click="togglePaper(paper.id)"
      >
        <el-checkbox
          :model-value="isSelected(paper.id)"
          :disabled="isDisabled(paper.id)"
          @click.stop
          @change="togglePaper(paper.id)"
        />
        <div class="picker-row-body">
          <div class="picker-row-title">{{ paper.title }}</div>
          <div class="picker-row-meta">{{ paper.filename }}</div>
        </div>
        <el-tag v-if="paper.category" size="small" effect="plain">{{ paper.category }}</el-tag>
      </div>
    </div>

    <el-empty
      v-else-if="papers.length === 0"
      :description="$t('paperPicker.emptyLibrary')"
      :image-size="60"
    >
      <el-button type="primary" @click="goLibrary">{{ $t('paperPicker.goLibrary') }}</el-button>
    </el-empty>
    <el-empty v-else :description="$t('paperPicker.noMatch')" :image-size="60" />

    <template #footer>
      <div class="picker-footer">
        <span class="picker-footer-count">{{ $t('paperPicker.countFooter', { count: modelValue.length, limit }) }}</span>
        <el-button type="primary" @click="onClose">{{ $t('paperPicker.confirm') }}</el-button>
      </div>
    </template>
  </el-drawer>
</template>

<script setup>
import { ref, computed } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Search } from '@element-plus/icons-vue'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const props = defineProps({
  papers: { type: Array, default: function() { return [] } },
  modelValue: { type: Array, default: function() { return [] } },
  limit: { type: Number, default: 3 },
  visible: { type: Boolean, default: false },
})

const emit = defineEmits(['update:modelValue', 'update:visible'])
const router = useRouter()

const searchQuery = ref('')
const categoryFilter = ref('')

const NO_CATEGORY = '__none__'

const categoryList = computed(function() {
  const cats = new Set()
  props.papers.forEach(function(p) {
    if (p.category) cats.add(p.category)
  })
  return Array.from(cats)
})

const filteredPapers = computed(function() {
  const q = searchQuery.value.trim().toLowerCase()
  return props.papers.filter(function(paper) {
    if (categoryFilter.value === NO_CATEGORY) {
      if (paper.category) return false
    } else if (categoryFilter.value && paper.category !== categoryFilter.value) {
      return false
    }
    if (q) {
      const hay = ((paper.title || '') + ' ' + (paper.filename || '')).toLowerCase()
      if (hay.indexOf(q) === -1) return false
    }
    return true
  })
})

const visibleIds = computed(function() {
  return filteredPapers.value.map(function(p) { return p.id })
})

const selectAll = computed(function() {
  return visibleIds.value.length > 0 && visibleIds.value.every(function(id) {
    return props.modelValue.includes(id)
  })
})

const isIndeterminate = computed(function() {
  const selectedCount = visibleIds.value.filter(function(id) {
    return props.modelValue.includes(id)
  }).length
  return selectedCount > 0 && selectedCount < visibleIds.value.length
})

function isSelected(id) {
  return props.modelValue.includes(id)
}

function isDisabled(id) {
  if (isSelected(id)) return false
  return props.modelValue.length >= props.limit
}

function handleSelectAll(val) {
  const next = props.modelValue.slice()
  visibleIds.value.forEach(function(id) {
    if (val) {
      if (next.length >= props.limit) return
      if (!next.includes(id)) next.push(id)
    } else {
      const idx = next.indexOf(id)
      if (idx !== -1) next.splice(idx, 1)
    }
  })
  if (val && next.length >= props.limit) {
    ElMessage.warning(t('paperPicker.msgMax', { count: props.limit }))
  }
  emit('update:modelValue', next)
}

function togglePaper(id) {
  if (isDisabled(id)) {
    ElMessage.warning(t('paperPicker.msgMax', { count: props.limit }))
    return
  }
  const next = props.modelValue.slice()
  const idx = next.indexOf(id)
  if (idx !== -1) {
    next.splice(idx, 1)
  } else {
    next.push(id)
  }
  emit('update:modelValue', next)
}

function onClose() {
  emit('update:visible', false)
}

function goLibrary() {
  emit('update:visible', false)
  router.push('/library')
}
</script>

<style scoped>
.picker-toolbar {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}

.picker-summary {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--mist);
  margin-bottom: 8px;
}

.picker-count {
  font-size: 12px;
  color: var(--slate);
}

.picker-list {
  max-height: calc(100vh - 300px);
  overflow-y: auto;
}

.picker-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 8px;
  margin-bottom: 6px;
  border: 1px solid var(--mist);
  cursor: pointer;
  transition: background 0.15s ease, border-color 0.15s ease;
}

.picker-row:hover {
  background: var(--sapphire-subtle);
  border-color: var(--sapphire-light);
}

.picker-row.selected {
  background: var(--sapphire-subtle);
  border-color: var(--sapphire);
}

.picker-row.disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.picker-row-body {
  flex: 1;
  min-width: 0;
}

.picker-row-title {
  font-size: 13px;
  color: var(--ink);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.picker-row.selected .picker-row-title {
  color: var(--sapphire);
  font-weight: 600;
}

.picker-row-meta {
  font-size: 12px;
  color: var(--slate);
  margin-top: 2px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.picker-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.picker-footer-count {
  font-size: 12px;
  color: var(--slate);
}
</style>