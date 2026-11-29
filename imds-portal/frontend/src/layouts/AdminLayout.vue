<script setup lang="ts">
/**
 * 外壳:深墨蓝侧边栏(品牌区+分割线) + 顶栏 + 内容区。(继承参考项目定稿布局)
 */
import { computed, h, onMounted, ref } from 'vue'
import { NButton, NLayout, NLayoutContent, NLayoutSider, NMenu, NTag, type MenuOption } from 'naive-ui'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import BrandMark from '@/components/BrandMark.vue'
import { setLocale } from '@/i18n'
import { useAuthStore } from '@/stores/auth'

const { t, locale } = useI18n()
const auth = useAuthStore()
const router = useRouter()
const route = useRoute()
const collapsed = ref(false)

function menuLink(label: string, to: string) {
  return () => h(RouterLink, { to }, { default: () => label })
}

const isAdmin = computed(() => auth.user?.is_admin ?? false)

const menuOptions = computed<MenuOption[]>(() => {
  const dataChildren = [
    { label: menuLink(t('menu.modules'), '/modules'), key: '/modules' },
    { label: menuLink(t('menu.parts'), '/parts'), key: '/parts' },
    { label: menuLink(t('menu.mail'), '/mail'), key: '/mail' },
    { label: menuLink(t('menu.stats'), '/stats'), key: '/stats' },
  ]
  const options: MenuOption[] = [
    { type: 'group', label: t('menu.modules') === t('menu.modules') ? '数据' : '数据', key: 'data-group', children: dataChildren },
  ]
  if (isAdmin.value) {
    options.push({
      type: 'group',
      label: t('menu.sysGroup'),
      key: 'sys-group',
      children: [
        { label: menuLink(t('menu.users'), '/users'), key: '/users' },
        { label: menuLink(t('menu.apikeys'), '/apikeys'), key: '/apikeys' },
      ],
    })
  }
  return options
})

const activeKey = computed(() => route.path)
const pageTitle = computed(() => t(String(route.meta.title ?? 'menu.modules')))
const isDev = import.meta.env.DEV

onMounted(() => {
  if (!auth.loaded) auth.fetchMe()
})

async function handleLogout(): Promise<void> {
  await auth.logout()
  router.push({ name: 'login' })
}
</script>

<template>
  <NLayout has-sider class="admin-layout">
    <NLayoutSider
      class="sider"
      collapse-mode="width"
      :collapsed="collapsed"
      :collapsed-width="56"
      :width="196"
      show-trigger
      bordered
      @collapse="collapsed = true"
      @expand="collapsed = false"
    >
      <div class="brand" :class="{ collapsed }">
        <BrandMark :size="28" />
        <Transition name="fade">
          <div v-if="!collapsed" class="brand-text">
            <span class="brand-name">{{ t('brand.name') }}</span>
            <span class="brand-sub">{{ t('brand.sub') }}</span>
          </div>
        </Transition>
      </div>
      <div class="brand-divider" />

      <NMenu
        class="sider-menu"
        :value="activeKey"
        :options="menuOptions"
        :collapsed="collapsed"
        :collapsed-width="56"
        :indent="18"
        size="small"
        inverted
      />

      <div class="sider-footer">
        <NTag v-if="!collapsed" size="small" :bordered="false" class="console-tag">{{ t('brand.tag') }}</NTag>
      </div>
    </NLayoutSider>

    <NLayout class="right-side">
      <header class="topbar">
        <span class="page-title">{{ pageTitle }}</span>
        <span class="spacer" />
        <NTag v-if="isDev" size="small" :bordered="false" type="warning">{{ t('topbar.dev') }}</NTag>
        <NButton
          size="tiny"
          quaternary
          class="lang-switch"
          @click="setLocale(locale === 'zh' ? 'en' : 'zh')"
        >
          {{ locale === 'zh' ? 'EN' : '中文' }}
        </NButton>
        <span class="username">{{ auth.user?.display_name || auth.user?.username }}</span>
        <NButton size="tiny" quaternary @click="handleLogout">{{ t('topbar.logout') }}</NButton>
      </header>
      <NLayoutContent class="content">
        <div class="content-inner">
          <router-view />
        </div>
      </NLayoutContent>
    </NLayout>
  </NLayout>
</template>

<style scoped>
.admin-layout {
  height: 100vh;
}

/* ---- 深墨蓝侧边栏 ---- */
.sider :deep(.n-layout-sider-scroll-container) {
  background: linear-gradient(180deg, #1c2534 0%, #19202c 100%);
  display: flex;
  flex-direction: column;
}
.sider :deep(.n-layout-sider-trigger) {
  background: #141b25;
  border-top: 1px solid rgba(255, 255, 255, 0.06);
}
.sider :deep(.n-layout-sider-trigger .n-layout-toggle-bar) {
  background: #3a4656;
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  min-height: 56px;
}
.brand.collapsed {
  justify-content: center;
  padding: 12px 0;
}
.brand-text {
  display: flex;
  flex-direction: column;
  line-height: 1.25;
}
.brand-name {
  color: #f2f6fa;
  font-weight: 600;
  font-size: 14px;
  letter-spacing: 0.3px;
  white-space: nowrap;
}
.brand-sub {
  color: #6b7684;
  font-size: 11px;
  white-space: nowrap;
}
.brand-divider {
  height: 1px;
  margin: 2px 12px 8px;
  background: linear-gradient(90deg, rgba(32, 128, 240, 0.55), rgba(255, 255, 255, 0.08));
}

.sider-menu {
  flex: 1;
  background: transparent !important;
}
.sider :deep(.n-menu .n-menu-item-group-title) {
  padding-left: 16px;
}

.sider-footer {
  padding: 10px 0 12px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
}
.console-tag {
  background: rgba(32, 128, 240, 0.22);
  color: #7cb8ff;
}

/* ---- 右侧 ---- */
.right-side {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.right-side :deep(.n-layout-scroll-container) {
  display: flex;
  flex-direction: column;
  height: 100%;
}
.content {
  flex: 1;
  min-height: 0;
  min-width: 0;
  overflow: auto;
}
.content :deep(.n-layout-scroll-container) {
  height: 100%;
  overflow-x: auto;
}
.content-inner {
  min-width: 1040px;
  height: 100%;
  padding: 14px;
  box-sizing: border-box;
}
.topbar {
  height: 46px;
  padding: 0 16px;
  display: flex;
  align-items: center;
  gap: 10px;
  background: #f7f9fb;
  border-bottom: 1px solid #dde3ea;
}
.page-title {
  font-weight: 600;
  font-size: 14px;
  color: #1f2225;
}
.spacer {
  flex: 1;
}
.lang-switch {
  font-weight: 600;
}
.username {
  font-size: 12px;
  color: #55595e;
}

.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.15s;
}
.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}
</style>
