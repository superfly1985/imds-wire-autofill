<script setup lang="ts">
/** 用户与权限:用户台账 + 启停/角色切换/密码重置(admin only,后端强校验)。 */
import { onMounted, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  NButton,
  NCard,
  NInput,
  NModal,
  NPopconfirm,
  NTable,
  NTag,
  useMessage,
} from 'naive-ui'
import { api } from '@/api/http'
import { useAuthStore } from '@/stores/auth'

const { t } = useI18n()
const message = useMessage()
const auth = useAuthStore()

interface UserRow {
  id: number
  username: string
  display_name: string
  email: string
  employee_number: string
  is_admin: boolean
  is_active: boolean
  created_at: string | null
  last_login_at: string | null
}

const users = ref<UserRow[]>([])
const resetTarget = ref<UserRow | null>(null)
const resetPwd = ref('')
const resetBusy = ref(false)

async function load(): Promise<void> {
  const data = await api<{ items: UserRow[] }>('/api/admin/users')
  users.value = data.items
}

async function patch(id: number, body: Record<string, boolean>): Promise<void> {
  await api(`/api/admin/users/${id}`, { method: 'PATCH', json: body })
  await load()
}

async function doReset(): Promise<void> {
  if (!resetTarget.value || resetPwd.value.length < 6) return
  resetBusy.value = true
  try {
    await api(`/api/admin/users/${resetTarget.value.id}/reset-password`, {
      method: 'POST',
      json: { password: resetPwd.value },
    })
    message.success('OK')
    resetTarget.value = null
    resetPwd.value = ''
  } finally {
    resetBusy.value = false
  }
}

function fmtTime(s: string | null): string {
  if (!s) return '—'
  return s.replace('T', ' ').slice(0, 19)
}

function isSelf(u: UserRow): boolean {
  return auth.user?.id === u.id
}

onMounted(load)
</script>

<template>
  <NCard size="small" :bordered="true">
    <NTable size="small" :bordered="true" striped>
      <thead>
        <tr>
          <th>{{ t('users.colEmpNo') }}</th>
          <th>{{ t('users.colUsername') }}</th>
          <th>{{ t('users.colName') }}</th>
          <th>{{ t('users.colEmail') }}</th>
          <th>{{ t('users.colRole') }}</th>
          <th>{{ t('users.colActive') }}</th>
          <th>{{ t('users.colLastLogin') }}</th>
          <th>{{ t('users.ops') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="u in users" :key="u.id">
          <td class="mono">{{ u.employee_number }}</td>
          <td>{{ u.username }}</td>
          <td>{{ u.display_name }}</td>
          <td>{{ u.email || '—' }}</td>
          <td>
            <NTag size="tiny" :type="u.is_admin ? 'warning' : 'default'" :bordered="false">
              {{ u.is_admin ? t('users.roleAdmin') : t('users.roleUser') }}
            </NTag>
          </td>
          <td>
            <NTag size="tiny" :type="u.is_active ? 'success' : 'error'" :bordered="false">
              {{ u.is_active ? t('common.enabled') : t('common.disabled') }}
            </NTag>
          </td>
          <td class="mono">{{ fmtTime(u.last_login_at) }}</td>
          <td class="ops">
            <div class="ops-inner">
              <NPopconfirm
                v-if="!isSelf(u)"
                @positive-click="patch(u.id, { is_admin: !u.is_admin })"
              >
                <template #trigger>
                  <NButton size="tiny" quaternary type="warning">
                    {{ u.is_admin ? t('users.opRemoveAdmin') : t('users.opMakeAdmin') }}
                  </NButton>
                </template>
                {{ u.display_name }}
              </NPopconfirm>
              <NPopconfirm
                v-if="!isSelf(u) && u.is_active"
                @positive-click="patch(u.id, { is_active: false })"
              >
                <template #trigger>
                  <NButton size="tiny" quaternary type="error">{{ t('users.opDisable') }}</NButton>
                </template>
                {{ u.display_name }}
              </NPopconfirm>
              <NButton
                v-if="!isSelf(u) && !u.is_active"
                size="tiny"
                quaternary
                type="primary"
                @click="patch(u.id, { is_active: true })"
              >
                {{ t('users.opEnable') }}
              </NButton>
              <NButton v-if="!isSelf(u)" size="tiny" quaternary @click="resetTarget = u; resetPwd = ''">
                {{ t('users.opResetPwd') }}
              </NButton>
            </div>
          </td>
        </tr>
      </tbody>
    </NTable>

    <!-- 重置密码 -->
    <NModal
      :show="resetTarget != null"
      preset="card"
      :title="t('users.resetPwdTitle', { name: resetTarget?.display_name ?? '' })"
      style="width: 380px"
      @update:show="(v: boolean) => { if (!v) resetTarget = null }"
    >
      <NInput
        v-model:value="resetPwd"
        type="password"
        show-password-on="click"
        :placeholder="t('login.regPassword')"
      />
      <template #footer>
        <div class="modal-actions">
          <NButton size="small" @click="resetTarget = null">{{ t('common.cancel') }}</NButton>
          <NButton size="small" type="primary" :loading="resetBusy" :disabled="resetPwd.length < 6" @click="doReset">
            {{ t('common.confirm') }}
          </NButton>
        </div>
      </template>
    </NModal>
  </NCard>
</template>

<style scoped>
.mono {
  font-family: ui-monospace, monospace;
}
.ops-inner {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
  min-height: 22px;
}
.modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
