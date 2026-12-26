import { createI18n } from 'vue-i18n'

import zhMessages from './locales/zh-CN'

type Locale = 'zh-CN' | 'en-US'

export const LOCALE_STORAGE_KEY = 'pigeonoj.locale'

function readSavedLocale(): Locale {
  try {
    return localStorage.getItem(LOCALE_STORAGE_KEY) === 'en-US' ? 'en-US' : 'zh-CN'
  } catch {
    return 'zh-CN'
  }
}

/**
 * 首屏只内置中文语言包；英文文案按需动态加载，
 * 避免中英两套全量文案（约入口 chunk 的一半）在首屏就全部下载。
 */
export const i18n = createI18n<any, Locale, false>({
  legacy: false,
  locale: 'zh-CN',
  fallbackLocale: 'zh-CN',
  // 初始只装中文；Record 断言使类型允许后续动态塞入英文包
  messages: { 'zh-CN': zhMessages } as Record<Locale, any>,
  // 缺 key 警告仅开发环境输出（vitest 的 MODE='test' 也静音，dict.spec 故意查未知键回退）
  missingWarn: import.meta.env.MODE === 'development',
  fallbackWarn: import.meta.env.MODE === 'development',
})

const loadedLocales = new Set<Locale>(['zh-CN'])

async function loadLocaleMessages(locale: Locale): Promise<void> {
  if (loadedLocales.has(locale)) return
  if (locale === 'en-US') {
    const { default: enMessages } = await import('./locales/en-US')
    i18n.global.setLocaleMessage('en-US', enMessages)
  }
  loadedLocales.add(locale)
}

let localeRequest = 0
async function changeLocale(locale: Locale, persist: boolean): Promise<void> {
  const request = ++localeRequest
  await loadLocaleMessages(locale)
  if (request !== localeRequest) return
  if (!persist && readSavedLocale() !== locale) {
    // Shared preference changed while this bundle was loading.
    await changeLocale(readSavedLocale(), false)
    return
  }
  i18n.global.locale.value = locale
  document.documentElement.lang = locale
  if (persist) {
    try {
      localStorage.setItem(LOCALE_STORAGE_KEY, locale)
    } catch {
      /* keep this tab's preference */
    }
  }
  window.dispatchEvent(new Event('pigeonoj:locale-change'))
}

// Never render an English locale before its dictionary has loaded.
export async function restoreLocale(): Promise<void> {
  try {
    await changeLocale(readSavedLocale(), false)
  } catch {
    document.documentElement.lang = i18n.global.locale.value
  }
}

export async function setLocale(locale: Locale): Promise<void> {
  await changeLocale(locale, true)
}

/** Other tabs apply the latest committed language, without a storage write loop. */
export async function syncLocale(): Promise<void> {
  try {
    await changeLocale(readSavedLocale(), false)
  } catch {
    /* keep loaded locale; a later event or refresh can retry */
  }
}
