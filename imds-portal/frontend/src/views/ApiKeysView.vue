<script setup lang="ts">
/** 密钥管理:API Key 台账,key 常驻显示可复制;启停;新建。 */
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  NButton,
  NCard,
  NInput,
  NPopconfirm,
  NTable,
  NTag,
  useMessage,
} from 'naive-ui'
import { api } from '@/api/http'

const { t } = useI18n()
const message = useMessage()

interface KeyRow {
  id: number
  name: string
  key_plain: string
  is_active: boolean
  created_at: string | null
  last_used_at: string | null
}

const keys = ref<KeyRow[]>([])
const newName = ref('')
const creating = ref(false)

async function load(): Promise<void> {
  const data = await api<{ keys: KeyRow[] }>('/api/apikeys')
  keys.value = data.keys
}

async function create(): Promise<void> {
  if (!newName.value.trim()) return
  creating.value = true
  try {
    await api('/api/apikeys', { method: 'POST', json: { name: newName.value.trim() } })
    newName.value = ''
    message.success(t('apikeys.created'))
    await load()
  } finally {
    creating.value = false
  }
}

async function toggle(k: KeyRow): Promise<void> {
  await api(`/api/apikeys/${k.id}`, { method: 'PATCH', json: { is_active: !k.is_active } })
  await load()
}

async function copyKey(raw: string): Promise<void> {
  await navigator.clipboard.writeText(raw)
  message.success(t('common.copied'))
}

function fmtTime(s: string | null): string {
  if (!s) return t('apikeys.neverUsed')
  return s.replace('T', ' ').slice(0, 19)
}

onMounted(load)
</script>

<template>
  <NCard size="small" :bordered="true">
    <div class="intro">
      {{ t('apikeys.intro') }}
      <span class="hint mono">{{ t('apikeys.headerHint') }}</span>
    </div>

    <div class="create-row">
      <NInput
        v-model:value="newName"
        size="small"
        clearable
        :placeholder="t('apikeys.namePh')"
        class="name-input"
        @keyup.enter="create"
      />
      <NButton size="small" type="primary" :loading="creating" :disabled="!newName.trim()" @click="create">
        {{ t('apikeys.create') }}
      </NButton>
    </div>

    <NTable size="small" :bordered="true" striped class="key-table">
      <thead>
        <tr>
          <th>{{ t('apikeys.colName') }}</th>
          <th>{{ t('apikeys.colKey') }}</th>
          <th>{{ t('apikeys.colCreated') }}</th>
          <th>{{ t('apikeys.colLastUsed') }}</th>
          <th>{{ t('apikeys.colActive') }}</th>
          <th>{{ t('users.ops') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="k in keys" :key="k.id">
          <td>{{ k.name }}</td>
          <td class="mono key-cell">
            <span class="key-text">{{ k.key_plain }}</span>
            <NButton size="tiny" quaternary type="primary" @click="copyKey(k.key_plain)">
              {{ t('common.copy') }}
            </NButton>
          </td>
          <td class="mono">{{ fmtTime(k.created_at) }}</td>
          <td class="mono">{{ fmtTime(k.last_used_at) }}</td>
          <td>
            <NTag size="tiny" :type="k.is_active ? 'success' : 'error'" :bordered="false">
              {{ k.is_active ? t('common.enabled') : t('common.disabled') }}
            </NTag>
          </td>
          <td>
            <NPopconfirm v-if="k.is_active" @positive-click="toggle(k)">
              <template #trigger>
                <NButton size="tiny" quaternary type="error">{{ t('apikeys.revoke') }}</NButton>
              </template>
              {{ k.name }}
            </NPopconfirm>
            <NButton v-else size="tiny" quaternary type="primary" @click="toggle(k)">
              {{ t('apikeys.restore') }}
            </NButton>
          </td>
        </tr>
        <tr v-if="keys.length === 0">
          <td colspan="6" class="empty-row">{{ t('common.empty') }}</td>
        </tr>
      </tbody>
    </NTable>
  </NCard>
</template>

<style scoped>
.intro {
  font-size: 12.5px;
  color: #55595e;
  margin-bottom: 12px;
}
.intro .hint {
  display: block;
  margin-top: 4px;
  color: #8a94a0;
  font-size: 11.5px;
}
.mono {
  font-family: ui-monospace, monospace;
}
.create-row {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}
.name-input {
  width: 240px;
}
.key-cell {
  white-space: nowrap;
}
.key-text {
  margin-right: 8px;
}
.empty-row {
  text-align: center;
  color: #9aa1a9;
  padding: 24px 0;
}
</style>
