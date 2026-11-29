<script setup lang="ts">
/**
 * 导入按钮(模块/零件页共用):选择 Excel → POST /api/import → 批次报告。
 * admin only(后端同样强校验);导入成功后 emit('imported') 交父页刷新。
 * 邮件通道约定:轮询命中 Excel 附件走后端 run_import(source=email),与此按钮同一管道。
 */
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  NAlert,
  NButton,
  NModal,
  NSpin,
  NUpload,
  useMessage,
  type UploadFileInfo,
} from 'naive-ui'
import { api, ApiError } from '@/api/http'
import { useAuthStore } from '@/stores/auth'

const emits = defineEmits<{ imported: [] }>()
const { t } = useI18n()
const auth = useAuthStore()
const message = useMessage()

const isAdmin = computed(() => auth.user?.is_admin ?? false)

const show = ref(false)
const fileList = ref<UploadFileInfo[]>([])
const busy = ref(false)
const error = ref('')
const result = ref<ImportResult | null>(null)

interface SheetStat {
  ok: number
  error: number
  new?: number
  upd?: number
  skip_website?: number
  skip_no_imds?: number
}
interface ImportResult {
  batch_id: number
  filename: string
  sheets: Record<string, SheetStat>
  rules: Record<string, number>
  warnings: string[]
  errors: string[]
  ok_rows: number
  warn_rows: number
  error_rows: number
}

function open(): void {
  show.value = true
  fileList.value = []
  error.value = ''
  result.value = null
}

async function handleImport(): Promise<void> {
  const item = fileList.value[0]
  const file = item?.file
  if (!file) {
    error.value = t('import.warnNoFile')
    return
  }
  busy.value = true
  error.value = ''
  try {
    const form = new FormData()
    form.append('file', file, item.name)
    result.value = await api<ImportResult>('/api/import', { method: 'POST', form })
    message.success(t('import.okMsg', { n: result.value.ok_rows }))
    emits('imported')
  } catch (err) {
    error.value = err instanceof ApiError ? err.message : t('import.failed')
  } finally {
    busy.value = false
  }
}

function sheetLabel(key: string): string {
  const known: Record<string, string> = {
    '基础信息': t('import.sheetMaster'),
    BOM: 'BOM',
    端子线径: t('import.sheetGauge'),
    'FAW-IMDS': 'FAW-IMDS',
    'PPE-IMDS': 'PPE-IMDS',
    'VOLVO-IMDS': 'VOLVO-IMDS',
    'FAW-CAMDS': 'CAMDS',
  }
  return known[key] ?? key
}
</script>

<template>
  <template v-if="isAdmin">
    <NButton size="small" type="primary" secondary @click="open">
      {{ t('import.btn') }}
    </NButton>

    <NModal
      v-model:show="show"
      preset="card"
      :title="t('import.btn')"
      style="width: 560px"
    >
      <div v-if="!result" class="step-upload">
        <NUpload
          v-model:file-list="fileList"
          :max="1"
          :default-upload="false"
          accept=".xlsx,.xlsm"
        >
          <NButton size="small">{{ t('import.pick') }}</NButton>
        </NUpload>
        <div class="tip">{{ t('import.tip') }}</div>
        <div class="form-error" aria-live="polite">
          <NAlert v-if="error" type="error" :show-icon="true">{{ error }}</NAlert>
        </div>
        <div class="actions">
          <NButton size="small" :disabled="busy" @click="show = false">
            {{ t('common.cancel') }}
          </NButton>
          <NButton
            size="small"
            type="primary"
            :loading="busy"
            :disabled="fileList.length === 0"
            @click="handleImport"
          >
            {{ t('import.confirm') }}
          </NButton>
        </div>
        <div v-if="busy" class="busy"><NSpin size="small" /> {{ t('import.busy') }}</div>
      </div>

      <div v-else class="step-result">
        <NAlert :type="result.error_rows > 0 ? 'warning' : 'success'" :show-icon="true">
          {{ t('import.done', { ok: result.ok_rows, warn: result.warn_rows, err: result.error_rows }) }}
          · #{{ result.batch_id }} {{ result.filename }}
        </NAlert>
        <table class="sheet-table">
          <thead>
            <tr>
              <th>{{ t('import.colSheet') }}</th>
              <th class="num">{{ t('import.colOk') }}</th>
              <th class="num">{{ t('import.colNew') }}</th>
              <th class="num">{{ t('import.colUpd') }}</th>
              <th class="num">{{ t('import.colSkip') }}</th>
              <th class="num">{{ t('import.colErr') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(stat, key) in result.sheets" :key="key">
              <td>{{ sheetLabel(String(key)) }}</td>
              <td class="num">{{ stat.ok }}</td>
              <td class="num">{{ stat.new ?? '—' }}</td>
              <td class="num">{{ stat.upd ?? '—' }}</td>
              <td class="num">
                {{ (stat.skip_website ?? 0) + (stat.skip_no_imds ?? 0) || '—' }}
              </td>
              <td class="num">{{ stat.error || '—' }}</td>
            </tr>
          </tbody>
        </table>

        <details v-if="result.warnings.length" class="detail-block">
          <summary>{{ t('import.warnings') }} ({{ result.warnings.length }})</summary>
          <ul>
            <li v-for="(w, i) in result.warnings" :key="i">{{ w }}</li>
          </ul>
        </details>
        <details v-if="result.errors.length" class="detail-block">
          <summary>{{ t('import.errors') }} ({{ result.errors.length }})</summary>
          <ul>
            <li v-for="(e, i) in result.errors" :key="i">{{ e }}</li>
          </ul>
        </details>

        <div class="actions">
          <NButton size="small" quaternary @click="open">{{ t('import.again') }}</NButton>
          <NButton size="small" type="primary" @click="show = false">
            {{ t('common.confirm') }}
          </NButton>
        </div>
      </div>
    </NModal>
  </template>
</template>

<style scoped>
.step-upload {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.tip {
  font-size: 12px;
  color: #8a9099;
}
.form-error:empty {
  display: none;
}
.actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
.busy {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: #666;
}
.step-result {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.sheet-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}
.sheet-table th,
.sheet-table td {
  border: 1px solid #e4e7ec;
  padding: 4px 8px;
}
.sheet-table th {
  background: #eef3f8;
}
.num {
  text-align: right;
  font-family: ui-monospace, monospace;
}
.detail-block {
  font-size: 12px;
}
.detail-block ul {
  margin: 6px 0 0;
  padding-left: 18px;
  max-height: 180px;
  overflow: auto;
}
</style>
