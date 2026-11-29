import { createI18n } from 'vue-i18n'
import { messages } from './messages'

export { messages }

/** 中英双语;选择持久化 localStorage(继承参考项目)。 */
const STORAGE_KEY = 'imds_locale'

function initialLocale(): string {
  const saved = localStorage.getItem(STORAGE_KEY)
  return saved === 'en' || saved === 'zh' ? saved : 'zh'
}

export const i18n = createI18n({
  legacy: false,
  locale: initialLocale(),
  fallbackLocale: 'zh',
  messages,
})

export function setLocale(locale: 'zh' | 'en'): void {
  i18n.global.locale.value = locale
  localStorage.setItem(STORAGE_KEY, locale)
  document.documentElement.lang = locale === 'zh' ? 'zh-CN' : 'en'
}
