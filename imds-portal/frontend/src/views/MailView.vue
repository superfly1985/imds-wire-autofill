<script setup lang="ts">
/** 邮件管理:邮箱配置 + worker 状态 + 处理历史 + 自检/测试。
 *
 * 后端约定:Excel 附件(文件名含 imds/bsmv/跟踪表/camds)自动走导入管道,
 * 与页面上传按钮共用 run_import;处理完成后向发件人回执汇总邮件。
 */
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  NButton,
  NCard,
  NInput,
  NInputNumber,
  NSelect,
  NSwitch,
  NTable,
  NTag,
  useMessage,
} from 'naive-ui'
import { api } from '@/api/http'
import { useAuthStore } from '@/stores/auth'

const { t } = useI18n()
const message = useMessage()
const auth = useAuthStore()

interface MailConfig {
  enabled: boolean
  imap_host: string
  imap_port: number
  email: string
  smtp_host: string
  smtp_port: number
  smtp_security: string
  imap_id_params: string
  use_idle: boolean
  poll_interval_seconds: number
  first_run_skip_history: boolean
  summary_enabled: boolean
  whitelist: string[]
  whitelist_enabled: boolean
  blacklist: string[]
  blacklist_enabled: boolean
  alert_recipients: string[]
  has_auth_code: boolean
  updated_at: string
}

interface MailState {
  enabled: boolean
  running: boolean
  idle: boolean
  uidvalidity: number
  last_uid: number
  last_poll_at: string
  last_success_at: string
  last_error: string
  consecutive_failures: number
}

interface HistoryRow {
  id: number
  created_at: string
  subject: string
  sender: string
  attachment_name: string
  result_type: string
  result_label: string
  rows_inserted: number
  rows_updated: number
  status: string
  error_detail: string
  backup_dir: string
}

interface StatRow {
  result_type: string
  result_label: string
  count: number
  rows_inserted: number
}

const cfg = ref<MailConfig | null>(null)
const authCode = ref('')
const whitelistText = ref('')
const blacklistText = ref('')
const alertText = ref('')
const saving = ref(false)
const st = ref<MailState | null>(null)
const pollingAction = ref(false)
const imapChecking = ref(false)
const smtpSending = ref(false)
const smtpTo = ref('')

const history = ref<HistoryRow[]>([])
const historyTotal = ref(0)
const historyPage = ref(1)
const historyDays = ref(30)
const historyType = ref('')
const historyStatus = ref('')
const stats = ref<StatRow[]>([])
const PAGE_SIZE = 20

const canEdit = computed(() => auth.user?.is_admin === true)

const typeOptions = computed(() => [
  { label: t('mail.resultAll'), value: '' },
  { label: t('mail.title') + ' · import', value: 'import' },
  { label: t('mail.title') + ' · duplicate', value: 'duplicate' },
  { label: t('mail.title') + ' · ignored', value: 'ignored' },
  { label: t('mail.title') + ' · failed', value: 'failed' },
])

const statusOptions = computed(() => [
  { label: t('mail.resultAll'), value: '' },
  { label: t('mail.statusSuccess'), value: 'success' },
  { label: t('mail.statusFailed'), value: 'failed' },
])

const dayOptions = computed(() => [
  { label: t('mail.days7'), value: 7 },
  { label: t('mail.days30'), value: 30 },
  { label: t('mail.days90'), value: 90 },
])

function fmtTime(s: string | null | undefined): string {
  if (!s) return '-'
  return s.replace('T', ' ').slice(0, 19)
}

async function loadConfig(): Promise<void> {
  cfg.value = await api<MailConfig>('/api/mail/config')
  whitelistText.value = cfg.value.whitelist.join('\n')
  blacklistText.value = cfg.value.blacklist.join('\n')
  alertText.value = cfg.value.alert_recipients.join('\n')
}

async function loadState(): Promise<void> {
  st.value = await api<MailState>('/api/mail/state')
}

async function loadHistory(): Promise<void> {
  const params = new URLSearchParams({
    days: String(historyDays.value),
    page: String(historyPage.value),
    page_size: String(PAGE_SIZE),
  })
  if (historyType.value) params.set('result_type', historyType.value)
  if (historyStatus.value) params.set('status', historyStatus.value)
  const data = await api<{ items: HistoryRow[]; total: number }>(
    `/api/mail/history?${params.toString()}`,
  )
  history.value = data.items
  historyTotal.value = data.total
}

async function loadStats(): Promise<void> {
  stats.value = await api<StatRow[]>(`/api/mail/history/stats?days=7`)
}

async function loadAll(): Promise<void> {
  await Promise.all([loadConfig(), loadState(), loadHistory(), loadStats()])
}

async function save(): Promise<void> {
  if (!cfg.value) return
  saving.value = true
  try {
    const payload = {
      ...cfg.value,
      auth_code: authCode.value,
      whitelist: whitelistText.value
        .split('\n')
        .map((s) => s.trim())
        .filter(Boolean),
      blacklist: blacklistText.value
        .split('\n')
        .map((s) => s.trim())
        .filter(Boolean),
      alert_recipients: alertText.value
        .split('\n')
        .map((s) => s.trim())
        .filter(Boolean),
    }
    cfg.value = await api<MailConfig>('/api/mail/config', { method: 'PUT', json: payload })
    authCode.value = ''
    message.success(t('mail.saved'))
    await loadState()
  } catch (e) {
    message.error(t('mail.secretMissing', { msg: (e as Error).message }))
  } finally {
    saving.value = false
  }
}

async function pollNow(): Promise<void> {
  pollingAction.value = true
  try {
    await api('/api/mail/poll-now', { method: 'POST' })
    message.success(t('mail.pollTriggered'))
  } catch {
    message.warning(t('mail.pollNotRunning'))
  } finally {
    pollingAction.value = false
  }
}

async function imapCheck(): Promise<void> {
  imapChecking.value = true
  try {
    const r = await api<{ ok: boolean; unread: number; idle: boolean }>('/api/mail/imap-check', {
      method: 'POST',
    })
    message.success(t('mail.imapOk', { n: r.unread, idle: r.idle ? '✓' : '✗' }))
  } catch (e) {
    message.error((e as Error).message)
  } finally {
    imapChecking.value = false
  }
}

async function smtpTest(): Promise<void> {
  if (!smtpTo.value.includes('@')) return
  smtpSending.value = true
  try {
    await api('/api/mail/smtp-test', { method: 'POST', json: { to: smtpTo.value.trim() } })
    message.success(t('mail.smtpOk'))
  } catch (e) {
    message.error((e as Error).message)
  } finally {
    smtpSending.value = false
  }
}

function resultTagType(r: HistoryRow): 'success' | 'error' | 'default' | 'warning' {
  if (r.status === 'failed') return 'error'
  if (r.result_type === 'ignored' || r.result_type === 'duplicate') return 'default'
  return 'success'
}

function changeFilter(): void {
  historyPage.value = 1
  void loadHistory()
}

function changePage(page: number): void {
  historyPage.value = page
  void loadHistory()
}

let timer: number | undefined
onMounted(() => {
  void loadAll()
  timer = window.setInterval(() => void loadState(), 15000)
})
onUnmounted(() => window.clearInterval(timer))
</script>

<template>
  <div class="mail-page">
    <NCard size="small" :bordered="true" class="block">
      <div class="intro">{{ t('mail.intro') }}</div>

      <div class="state-bar">
        <template v-if="st">
          <NTag size="small" :type="st.running ? 'success' : 'default'" :bordered="false">
            {{ st.running ? t('mail.stateRunning') : t('mail.stateStopped') }}
          </NTag>
          <NTag v-if="st.running" size="small" type="info" :bordered="false">
            {{ st.idle ? t('mail.stateIdle') : t('mail.statePoll') }}
          </NTag>
          <span class="state-item">{{ t('mail.lastPoll') }}: {{ fmtTime(st.last_poll_at) }}</span>
          <span class="state-item">{{ t('mail.lastSuccess') }}: {{ fmtTime(st.last_success_at) }}</span>
          <span class="state-item">{{ t('mail.lastUid') }}: {{ st.last_uid }}</span>
          <NButton
            v-if="canEdit"
            size="tiny"
            type="primary"
            :loading="pollingAction"
            @click="pollNow"
          >
            {{ t('mail.pollNow') }}
          </NButton>
        </template>
        <span v-if="st?.last_error" class="state-error">{{ t('mail.lastError') }}: {{ st.last_error }}</span>
      </div>

      <div v-if="stats.length" class="stats-row">
        <div v-for="s in stats" :key="s.result_type" class="stat-chip">
          <span class="stat-num">{{ s.count }}</span>
          <span class="stat-label">{{ s.result_label }}</span>
          <span class="stat-rows">{{ s.rows_inserted }}+</span>
        </div>
        <span class="stat-days">{{ t('mail.statDays', { days: 7 }) }}</span>
      </div>
    </NCard>

    <NCard v-if="canEdit && cfg" size="small" :bordered="true" :title="t('mail.cfgTitle')" class="block">
      <div class="form-grid">
        <label class="fld">
          <span class="fld-label">{{ t('mail.imapHost') }}</span>
          <NInput v-model:value="cfg.imap_host" size="small" />
        </label>
        <label class="fld">
          <span class="fld-label">{{ t('mail.imapPort') }}</span>
          <NInputNumber v-model:value="cfg.imap_port" size="small" :show-button="false" class="num" />
        </label>
        <label class="fld">
          <span class="fld-label">{{ t('mail.email') }}</span>
          <NInput v-model:value="cfg.email" size="small" placeholder="name@company.com" />
        </label>
        <label class="fld">
          <span class="fld-label">{{ t('mail.authCode') }}<em v-if="cfg.has_auth_code" class="saved-mark">{{ t('mail.authCodeSaved') }}</em></span>
          <NInput
            v-model:value="authCode"
            type="password"
            show-password-on="click"
            size="small"
            :placeholder="t('mail.authCodePh')"
          />
        </label>
        <label class="fld">
          <span class="fld-label">{{ t('mail.smtpHost') }}</span>
          <NInput v-model:value="cfg.smtp_host" size="small" />
        </label>
        <label class="fld">
          <span class="fld-label">{{ t('mail.smtpPort') }}</span>
          <NInputNumber v-model:value="cfg.smtp_port" size="small" :show-button="false" class="num" />
        </label>
        <label class="fld">
          <span class="fld-label">{{ t('mail.smtpSecurity') }}</span>
          <NSelect
            v-model:value="cfg.smtp_security"
            size="small"
            :options="[{ label: 'SSL', value: 'ssl' }, { label: 'STARTTLS', value: 'starttls' }]"
          />
        </label>
        <label class="fld">
          <span class="fld-label">{{ t('mail.pollInterval') }}</span>
          <NInputNumber v-model:value="cfg.poll_interval_seconds" size="small" :min="15" :max="86400" :show-button="false" class="num" />
        </label>
        <div class="fld switches">
          <label class="sw-row">
            <NSwitch v-model:value="cfg.enabled" size="small" />
            <span>{{ t('mail.enabled') }}</span>
          </label>
          <label class="sw-row">
            <NSwitch v-model:value="cfg.use_idle" size="small" />
            <span>{{ t('mail.idle') }}</span>
          </label>
          <label class="sw-row">
            <NSwitch v-model:value="cfg.first_run_skip_history" size="small" />
            <span>{{ t('mail.skipHistory') }}</span>
          </label>
          <label class="sw-row">
            <NSwitch v-model:value="cfg.summary_enabled" size="small" />
            <span>{{ t('mail.summaryMail') }}</span>
          </label>
        </div>
        <div class="fld area">
          <span class="fld-label">
            <NSwitch v-model:value="cfg.whitelist_enabled" size="small" class="lbl-switch" />
            {{ t('mail.whitelist') }}
          </span>
          <NInput
            v-model:value="whitelistText"
            type="textarea"
            size="small"
            rows="3"
            :placeholder="t('mail.whitelistPh')"
            :disabled="!cfg.whitelist_enabled"
          />
          <span class="fld-tip">{{ t('mail.whitelistTip') }}</span>
        </div>
        <div class="fld area">
          <span class="fld-label">
            <NSwitch v-model:value="cfg.blacklist_enabled" size="small" class="lbl-switch" />
            {{ t('mail.blacklist') }}
          </span>
          <NInput
            v-model:value="blacklistText"
            type="textarea"
            size="small"
            rows="3"
            :placeholder="t('mail.blacklistPh')"
            :disabled="!cfg.blacklist_enabled"
          />
          <span class="fld-tip">{{ t('mail.blacklistTip') }}</span>
        </div>
        <label class="fld area">
          <span class="fld-label">{{ t('mail.alertRecipients') }}</span>
          <NInput v-model:value="alertText" type="textarea" size="small" rows="3" :placeholder="t('mail.alertPh')" />
        </label>
      </div>

      <div class="ops-row">
        <NButton size="small" type="primary" :loading="saving" @click="save">{{ t('mail.save') }}</NButton>
        <NButton size="small" :loading="imapChecking" :disabled="!cfg.email || !cfg.has_auth_code" @click="imapCheck">
          {{ t('mail.imapCheck') }}
        </NButton>
        <NInput v-model:value="smtpTo" size="small" :placeholder="t('mail.smtpTestTo')" class="smtp-to" />
        <NButton size="small" :loading="smtpSending" :disabled="!smtpTo.includes('@') || !cfg.has_auth_code" @click="smtpTest">
          {{ t('mail.smtpTest') }}
        </NButton>
      </div>
    </NCard>

    <NCard size="small" :bordered="true" :title="t('mail.historyTitle')" class="block">
      <div class="hist-filters">
        <span class="tb-label">{{ t('mail.filterDays') }}</span>
        <NSelect v-model:value="historyDays" size="small" :options="dayOptions" class="sel-days" @update:value="changeFilter" />
        <span class="tb-label">{{ t('mail.colResult') }}</span>
        <NSelect v-model:value="historyType" size="small" :options="typeOptions" class="sel-type" @update:value="changeFilter" />
        <span class="tb-label">{{ t('mail.colStatus') }}</span>
        <NSelect v-model:value="historyStatus" size="small" :options="statusOptions" class="sel-type" @update:value="changeFilter" />
        <span class="hist-total">{{ historyTotal }}</span>
      </div>

      <NTable size="small" :bordered="true" striped>
        <thead>
          <tr>
            <th>{{ t('mail.colTime') }}</th>
            <th>{{ t('mail.colSubject') }}</th>
            <th>{{ t('mail.colSender') }}</th>
            <th>{{ t('mail.colAttachment') }}</th>
            <th>{{ t('mail.colResult') }}</th>
            <th>{{ t('mail.colRows') }}</th>
            <th>{{ t('mail.colStatus') }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in history" :key="r.id">
            <td class="mono nowrap">{{ fmtTime(r.created_at) }}</td>
            <td class="clip" :title="r.subject">{{ r.subject || '-' }}</td>
            <td class="clip" :title="r.sender">{{ r.sender || '-' }}</td>
            <td class="clip" :title="r.attachment_name">{{ r.attachment_name || '-' }}</td>
            <td>
              <NTag size="tiny" :type="resultTagType(r)" :bordered="false">{{ r.result_label }}</NTag>
            </td>
            <td class="mono">{{ r.status === 'success' && r.result_type === 'import' ? `${r.rows_inserted} / ${r.rows_updated}` : '-' }}</td>
            <td>
              <template v-if="r.status === 'failed'">
                <span class="err-cell" :title="r.error_detail">{{ t('mail.statusFailed') }}: {{ r.error_detail.slice(0, 60) }}</span>
              </template>
              <span v-else-if="r.backup_dir" class="backup-mark" :title="`${t('mail.backupTip')}: ${r.backup_dir}`">✓</span>
              <span v-else>-</span>
            </td>
          </tr>
          <tr v-if="history.length === 0">
            <td colspan="7" class="empty-row">{{ t('common.empty') }}</td>
          </tr>
        </tbody>
      </NTable>

      <div v-if="historyTotal > PAGE_SIZE" class="pager">
        <NButton size="tiny" :disabled="historyPage <= 1" @click="changePage(historyPage - 1)">‹</NButton>
        <span class="pager-info">{{ historyPage }} / {{ Math.ceil(historyTotal / PAGE_SIZE) }}</span>
        <NButton size="tiny" :disabled="historyPage >= Math.ceil(historyTotal / PAGE_SIZE)" @click="changePage(historyPage + 1)">›</NButton>
      </div>
    </NCard>
  </div>
</template>

<style scoped>
.mail-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.block {
  width: 100%;
}
.intro {
  font-size: 12.5px;
  color: #55595e;
  margin-bottom: 10px;
  line-height: 1.6;
}
.state-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding: 8px 0 2px;
}
.state-item {
  font-size: 12px;
  color: #6b7280;
}
.state-error {
  width: 100%;
  font-size: 12px;
  color: #c0392b;
  word-break: break-all;
}
.stats-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 8px;
  flex-wrap: wrap;
}
.stat-chip {
  display: flex;
  align-items: baseline;
  gap: 4px;
  background: #f4f6f8;
  border-radius: 6px;
  padding: 4px 10px;
}
.stat-num {
  font-size: 18px;
  font-weight: 600;
}
.stat-label {
  font-size: 12px;
  color: #6b7280;
}
.stat-rows {
  font-size: 11px;
  color: #9aa1a9;
}
.stat-days {
  font-size: 11.5px;
  color: #9aa1a9;
}
.form-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px 16px;
}
.fld {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.fld-label {
  font-size: 12px;
  color: #55595e;
  display: flex;
  align-items: center;
  gap: 6px;
}
.lbl-switch {
  margin-right: 2px;
}
.saved-mark {
  font-style: normal;
  margin-left: 6px;
  color: #9aa1a9;
  font-size: 11px;
}
.fld-tip {
  font-size: 11px;
  color: #9aa1a9;
}
.fld.area {
  grid-column: span 2;
}
.fld.switches {
  grid-column: span 2;
  flex-direction: row;
  flex-wrap: wrap;
  gap: 8px 18px;
  align-items: center;
}
.sw-row {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  color: #374151;
}
.num {
  width: 100%;
}
.ops-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 14px;
}
.smtp-to {
  width: 240px;
}
.hist-filters {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}
.tb-label {
  font-size: 12px;
  color: #6b7280;
}
.sel-days {
  width: 110px;
}
.sel-type {
  width: 150px;
}
.hist-total {
  margin-left: auto;
  font-size: 12.5px;
  color: #6b7280;
}
.mono {
  font-family: ui-monospace, monospace;
}
.nowrap {
  white-space: nowrap;
}
.clip {
  max-width: 200px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.err-cell {
  color: #c0392b;
  font-size: 12px;
}
.backup-mark {
  color: #1a7f37;
}
.empty-row {
  text-align: center;
  color: #9aa1a9;
  padding: 24px 0;
}
.pager {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 8px;
}
.pager-info {
  font-size: 12px;
  color: #6b7280;
}
@media (max-width: 1100px) {
  .form-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
