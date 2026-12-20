<template>
  <el-dialog
    :model-value="modelValue"
    :title="isEdit ? $t('template.editTitle') : $t('template.newTitle')"
    width="700px"
    @update:model-value="val => emit('update:modelValue', val)"
    @close="handleClose"
  >
    <div v-if="loading" style="text-align: center; padding: 40px">
      <el-icon :size="32" class="loading-spin"><Loading /></el-icon>
    </div>
    <div v-else>
      <el-form :model="form" label-width="80px">
        <el-form-item :label="$t('template.nameLabel')" required>
          <el-input v-model="form.name" maxlength="50" :placeholder="$t('template.namePlaceholder')" />
        </el-form-item>
        <el-form-item :label="$t('template.descLabel')">
          <el-input v-model="form.description" type="textarea" :rows="2" maxlength="200" :placeholder="$t('template.descPlaceholder')" />
        </el-form-item>
      </el-form>

      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px">
        <span style="font-weight: 600; font-size: 14px">{{ $t('template.categoryFieldTitle') }}</span>
        <div>
          <el-button size="small" type="primary" @click="addCategory" :disabled="form.categories.length >= maxCategories">
            {{ $t('template.addCategory') }}
          </el-button>
          <span style="margin-left: 8px; font-size: 12px; color: #909399">
            {{ $t('template.categoryCount', { count: form.categories.length, max: maxCategories }) }}
          </span>
        </div>
      </div>
      <div style="font-size: 12px; color: #909399; margin: 0 0 12px">
        {{ $t('template.fieldNameHint') }}
      </div>
      <div
        v-for="(cat, catIdx) in form.categories"
        :key="catIdx"
        style="border: 1px solid #e4e7ed; border-radius: 6px; padding: 16px; margin-bottom: 12px"
      >
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px">
          <el-input v-model="cat.name" style="width: 200px" :placeholder="$t('template.categoryNamePlaceholder')" size="small" />
          <div>
            <el-button size="small" @click="addField(catIdx)" :disabled="cat.fields.length >= maxFieldsPerCategory">
              {{ $t('template.addField') }}
            </el-button>
            <el-button size="small" type="danger" text @click="removeCategory(catIdx)">
              {{ $t('template.deleteCategory') }}
            </el-button>
          </div>
        </div>

        <div
          v-for="(field, fieldIdx) in cat.fields"
          :key="fieldIdx"
          style="display: flex; gap: 8px; margin-bottom: 8px; align-items: flex-start"
        >
          <el-input v-model="field.name" :placeholder="$t('template.fieldNamePlaceholder')" size="small" style="width: 140px" />
          <el-input v-model="field.description" :placeholder="$t('template.fieldDescPlaceholder')" size="small" />
          <el-button size="small" type="danger" text @click="removeField(catIdx, fieldIdx)">
            {{ $t('template.removeField') }}
          </el-button>
        </div>
        <div v-if="cat.fields.length === 0" style="text-align: center; color: #c0c4cc; font-size: 12px; padding: 8px">
          {{ $t('template.noFieldsHint') }}
        </div>
        <div style="text-align: right; font-size: 12px; color: #909399; margin-top: 4px">
          {{ $t('template.fieldCount', { count: cat.fields.length, max: maxFieldsPerCategory }) }}
        </div>
      </div>

      <div v-if="form.categories.length === 0" style="text-align: center; color: #c0c4cc; padding: 24px; border: 1px dashed #dcdfe6; border-radius: 6px">
        {{ $t('template.noCategoriesHint') }}
      </div>
    </div>

    <template #footer>
      <el-button @click="handleClose">{{ $t('common.cancel') }}</el-button>
      <el-button type="primary" :loading="saving" @click="handleSave">{{ $t('common.save') }}</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { ref, computed, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Loading } from '@element-plus/icons-vue'
import { extractionApi } from '../api/extraction'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()

const props = defineProps({
  modelValue: Boolean,
  templateId: { type: Number, default: null },
  maxCategories: { type: Number, default: 8 },
  maxFieldsPerCategory: { type: Number, default: 8 },
})
const emit = defineEmits(['update:modelValue', 'saved'])

const loading = ref(false)
const saving = ref(false)
const isEdit = computed(() => !!props.templateId)

const emptyForm = () => ({
  name: '',
  description: '',
  categories: [{ name: '', fields: [{ name: '', description: '' }] }],
})
const form = ref(emptyForm())

// 新建模板时，以系统默认模板的分类与字段为基础，供用户增删改
const cloneSystemTemplate = async () => {
  try {
    const res = await extractionApi.listTemplates()
    const system = (res.templates || []).find(t => t.is_system)
    if (!system) return false
    const detail = await extractionApi.getTemplate(system.id)
    if (!detail.template?.categories?.length) return false
    form.value = {
      name: '',
      description: '',
      categories: detail.template.categories.map(c => ({
        name: c.name,
        fields: c.fields.map(f => ({ name: f.name, description: f.description || '' })),
      })),
    }
    return true
  } catch (e) {
    console.error('加载系统模板失败:', e)
    return false
  }
}

watch(() => props.modelValue, async (val) => {
  if (val) {
    if (props.templateId) {
      loading.value = true
      try {
        const res = await extractionApi.getTemplate(props.templateId)
        form.value = {
          name: res.template.name,
          description: res.template.description || '',
          categories: res.template.categories.map(c => ({
            id: c.id,
            name: c.name,
            fields: c.fields.map(f => ({ id: f.id, name: f.name, description: f.description }))
          }))
        }
      } catch (e) {
        ElMessage.error(t('template.msgLoadFailed'))
      } finally {
        loading.value = false
      }
    } else {
      loading.value = true
      const loaded = await cloneSystemTemplate()
      if (!loaded) {
        form.value = emptyForm()
      }
      loading.value = false
    }
  }
})

const addCategory = () => {
  if (form.value.categories.length >= props.maxCategories) return
  form.value.categories.push({ name: '', fields: [{ name: '', description: '' }] })
}

const removeCategory = (catIdx) => {
  ElMessageBox.confirm(t('template.confirmDeleteCategory'), t('template.confirmDeleteCategoryTitle'), { type: 'warning', confirmButtonText: t('common.confirm'), cancelButtonText: t('common.cancel') })
    .then(() => {
      form.value.categories.splice(catIdx, 1)
    })
    .catch(() => {})
}

const addField = (catIdx) => {
  const cat = form.value.categories[catIdx]
  if (cat.fields.length >= props.maxFieldsPerCategory) return
  cat.fields.push({ name: '', description: '' })
}

const removeField = (catIdx, fieldIdx) => {
  form.value.categories[catIdx].fields.splice(fieldIdx, 1)
}

const validate = () => {
  if (!form.value.name.trim()) {
    ElMessage.warning(t('template.msgNameRequired'))
    return false
  }
  if (form.value.categories.length === 0) {
    ElMessage.warning(t('template.msgNeedCategory'))
    return false
  }
  for (const cat of form.value.categories) {
    if (!cat.name.trim()) {
      ElMessage.warning(t('template.msgCategoryNameRequired'))
      return false
    }
    if (cat.fields.length === 0) {
      ElMessage.warning(t('template.msgNeedField', { name: cat.name }))
      return false
    }
    for (const field of cat.fields) {
      if (!field.name.trim()) {
        ElMessage.warning(t('template.msgEmptyFieldName', { name: cat.name }))
        return false
      }
    }
  }
  return true
}

const handleSave = async () => {
  if (!validate()) return
  saving.value = true
  try {
    const payload = {
      name: form.value.name.trim(),
      description: form.value.description,
      categories: form.value.categories.map(c => ({
        name: c.name.trim(),
        fields: c.fields.map(f => ({
          name: f.name.trim(),
          description: f.description || '',
        }))
      }))
    }
    if (isEdit.value) {
      await extractionApi.updateTemplate(props.templateId, payload)
      ElMessage.success(t('template.msgUpdated'))
    } else {
      await extractionApi.createTemplate(payload)
      ElMessage.success(t('template.msgCreated'))
    }
    emit('saved')
    emit('update:modelValue', false)
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || t('template.msgSaveFailed'))
  } finally {
    saving.value = false
  }
}

const handleClose = () => {
  emit('update:modelValue', false)
}
</script>

<style scoped>
.loading-spin {
  animation: spin 1s linear infinite;
  display: inline-block;
}
@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}
</style>
