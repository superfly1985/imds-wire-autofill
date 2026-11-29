<script setup lang="ts">
/**
 * 登录页:深墨蓝品牌区 + 白色表单卡(继承参考项目)。
 * 登录/注册双 Tab + UAP 单点登录;首位注册用户自动成为管理员。
 */
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { NAlert, NButton, NForm, NFormItem, NInput, NResult, NTabPane, NTabs, useMessage } from 'naive-ui'
import BrandMark from '@/components/BrandMark.vue'
import { api, ApiError } from '@/api/http'
import { useAuthStore } from '@/stores/auth'

const { t } = useI18n()
const auth = useAuthStore()
const router = useRouter()
const route = useRoute()
const message = useMessage()

// UAP 单点登录入口是否可用(后端 /uap/config 返回 enabled)
const uapEnabled = ref(false)
onMounted(async () => {
  try {
    const cfg = await api<{ enabled: boolean }>('/api/auth/uap/config')
    uapEnabled.value = cfg.enabled
  } catch {
    uapEnabled.value = false
  }
})

function uapLogin(): void {
  // 整页跳转(UAP 禁 iframe);回调成功后后端 302 回 return_to 并带 uap=success
  window.location.href = `/api/auth/uap/start?return_to=${encodeURIComponent(returnTo.value)}`
}

const returnTo = computed(() => {
  const r = route.query.return_to
  return typeof r === 'string' && r.startsWith('/') && !r.startsWith('//') ? r : '/modules'
})

const loginForm = reactive({ account: '', password: '' })
const loginBusy = ref(false)
const loginError = ref('')
const accountInput = ref<InstanceType<typeof NInput> | null>(null)
const passwordInput = ref<InstanceType<typeof NInput> | null>(null)

async function handleLogin(): Promise<void> {
  loginError.value = ''
  if (!loginForm.account || !loginForm.password) {
    loginError.value = t('login.warnRequired')
    ;(loginForm.account ? passwordInput.value : accountInput.value)?.focus()
    return
  }
  loginBusy.value = true
  try {
    await auth.loginPassword(loginForm.account, loginForm.password)
    router.push(returnTo.value)
  } catch (err) {
    loginError.value = err instanceof ApiError ? err.message : t('login.loginFailed')
    accountInput.value?.focus()
  } finally {
    loginBusy.value = false
  }
}

const regForm = reactive({ employee_number: '', name: '', password: '', email: '', username: '' })
const regBusy = ref(false)
const regError = ref('')
const empNoInput = ref<InstanceType<typeof NInput> | null>(null)
const nameInput = ref<InstanceType<typeof NInput> | null>(null)
const regPasswordInput = ref<InstanceType<typeof NInput> | null>(null)

async function handleRegister(): Promise<void> {
  regError.value = ''
  if (!regForm.employee_number || !regForm.name || !regForm.password) {
    regError.value = t('login.warnRegRequired')
    if (!regForm.employee_number) empNoInput.value?.focus()
    else if (!regForm.name) nameInput.value?.focus()
    else regPasswordInput.value?.focus()
    return
  }
  if (regForm.password.length < 6) {
    regError.value = t('login.warnPwdLen')
    regPasswordInput.value?.focus()
    return
  }
  regBusy.value = true
  try {
    await auth.register({
      employee_number: regForm.employee_number,
      name: regForm.name,
      password: regForm.password,
      email: regForm.email || undefined,
      username: regForm.username || undefined,
    })
    message.success(t('login.regOk'))
    router.push(returnTo.value)
  } catch (err) {
    regError.value = err instanceof ApiError ? err.message : t('login.regFailed')
  } finally {
    regBusy.value = false
  }
}
</script>

<template>
  <main class="login-page">
    <aside class="brand-panel">
      <div class="brand-top">
        <BrandMark :size="34" />
        <span class="console-tag">IMDS Portal</span>
      </div>
      <div class="brand-main">
        <h1 class="brand-name">{{ t('brand.name') }}</h1>
        <p class="brand-sub">{{ t('brand.sub') }}</p>
        <div class="brand-divider" aria-hidden="true" />
        <p class="tagline">{{ t('login.tagline') }}</p>
      </div>
    </aside>

    <section class="form-area">
      <div class="card">
        <NResult v-if="auth.user" status="success" :title="t('login.signedIn')" :description="auth.user.display_name">
          <template #footer>
            <div class="result-actions">
              <NButton type="primary" tag="a" :href="returnTo">{{ t('login.goHome') }}</NButton>
              <NButton quaternary @click="auth.logout()">{{ t('login.switchAccount') }}</NButton>
            </div>
          </template>
        </NResult>

        <NTabs v-else type="segment" size="large" :animated="false">
          <NTabPane name="password" :tab="t('login.tabSignIn')">
            <NForm :show-feedback="false" class="form" @submit.prevent="handleLogin">
              <div class="form-error" aria-live="polite">
                <NAlert v-if="loginError" type="error" :show-icon="true">{{ loginError }}</NAlert>
              </div>
              <NFormItem :label="t('login.account')">
                <NInput
                  ref="accountInput"
                  v-model:value="loginForm.account"
                  :placeholder="t('login.accountPh')"
                  :input-props="{ autocomplete: 'username', 'aria-label': t('login.account'), spellcheck: false }"
                />
              </NFormItem>
              <NFormItem :label="t('login.password')">
                <NInput
                  ref="passwordInput"
                  v-model:value="loginForm.password"
                  type="password"
                  show-password-on="click"
                  :placeholder="t('login.passwordPh')"
                  :input-props="{ autocomplete: 'current-password', 'aria-label': t('login.password') }"
                  @keyup.enter="handleLogin"
                />
              </NFormItem>
              <NButton type="primary" block :loading="loginBusy" attr-type="submit">
                {{ t('login.signIn') }}
              </NButton>
            </NForm>
          </NTabPane>

          <NTabPane name="register" :tab="t('login.tabRegister')">
            <NForm :show-feedback="false" class="form" @submit.prevent="handleRegister">
              <div class="form-error" aria-live="polite">
                <NAlert v-if="regError" type="error" :show-icon="true">{{ regError }}</NAlert>
              </div>
              <NFormItem :label="t('login.empNo')">
                <NInput
                  ref="empNoInput"
                  v-model:value="regForm.employee_number"
                  :placeholder="t('login.empNoPh')"
                  :input-props="{ autocomplete: 'off', 'aria-label': t('login.empNo'), spellcheck: false }"
                />
              </NFormItem>
              <NFormItem :label="t('login.name')">
                <NInput
                  ref="nameInput"
                  v-model:value="regForm.name"
                  :placeholder="t('login.namePh')"
                  :input-props="{ autocomplete: 'name', 'aria-label': t('login.name') }"
                />
              </NFormItem>
              <NFormItem :label="t('login.regPassword')">
                <NInput
                  ref="regPasswordInput"
                  v-model:value="regForm.password"
                  type="password"
                  show-password-on="click"
                  :placeholder="t('login.regPasswordPh')"
                  :input-props="{ autocomplete: 'new-password', 'aria-label': t('login.regPassword') }"
                />
              </NFormItem>
              <NFormItem :label="t('login.email')">
                <NInput v-model:value="regForm.email" :placeholder="t('login.email')" />
              </NFormItem>
              <NFormItem :label="t('login.username')">
                <NInput v-model:value="regForm.username" :placeholder="t('login.username')" />
              </NFormItem>
              <NButton type="primary" block :loading="regBusy" attr-type="submit">
                {{ t('login.registerBtn') }}
              </NButton>
              <div class="hint">{{ t('login.firstUserHint') }}</div>
            </NForm>
          </NTabPane>
        </NTabs>

        <template v-if="uapEnabled && !auth.user">
          <div class="uap-divider" aria-hidden="true">
            <span class="uap-divider-text">{{ t('login.uapDivider') }}</span>
          </div>
          <NButton block size="large" @click="uapLogin">
            {{ t('login.uapButton') }}
          </NButton>
        </template>
      </div>
    </section>
  </main>
</template>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  background: linear-gradient(160deg, #1c2534 0%, #19202c 100%);
  color: #e8edf4;
}
.brand-panel {
  flex: 1 1 46%;
  min-width: 0;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: 44px 52px;
}
.brand-top {
  display: flex;
  align-items: center;
  gap: 12px;
}
.console-tag {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 4px;
  background: rgba(32, 128, 240, 0.22);
  color: #7cb8ff;
}
.brand-main {
  padding-bottom: 8vh;
}
.brand-name {
  margin: 0;
  font-size: 30px;
  font-weight: 700;
  color: #f2f6fa;
  letter-spacing: 0.5px;
}
.brand-sub {
  margin: 8px 0 0;
  color: #8b97a8;
  font-size: 14px;
}
.brand-divider {
  height: 1px;
  margin: 22px 0 18px;
  background: linear-gradient(90deg, rgba(32, 128, 240, 0.55), rgba(255, 255, 255, 0.08));
}
.tagline {
  margin: 0;
  color: #aeb9c8;
  font-size: 15px;
  line-height: 1.7;
}
.form-area {
  flex: 1 1 54%;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 32px 24px;
}
.card {
  width: min(420px, 100%);
  background: #fff;
  border-radius: 12px;
  padding: 26px 28px 24px;
  box-shadow: 0 16px 48px rgba(6, 12, 24, 0.4);
  color: #1f2225;
}
.form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-top: 14px;
}
.form-error:empty {
  display: none;
}
.result-actions {
  display: flex;
  gap: 10px;
  justify-content: center;
}
.hint {
  font-size: 12px;
  color: #9aa1a9;
  text-align: center;
}
.uap-divider {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 18px 0 14px;
}
.uap-divider::before,
.uap-divider::after {
  content: '';
  flex: 1;
  height: 1px;
  background: #e4e7ec;
}
.uap-divider-text {
  font-size: 12px;
  color: #9aa1a9;
}

@media (max-width: 900px) {
  .login-page {
    flex-direction: column;
  }
  .brand-panel {
    flex: none;
    flex-direction: row;
    align-items: center;
    gap: 12px;
    padding: 20px 20px 12px;
  }
  .brand-main {
    padding-bottom: 0;
  }
  .brand-name {
    font-size: 20px;
  }
  .brand-sub,
  .brand-divider,
  .tagline,
  .console-tag {
    display: none;
  }
  .form-area {
    flex: 1;
    align-items: flex-start;
    padding-top: 20px;
  }
}
</style>
