import { createI18n } from 'vue-i18n'

import zhMessages from './locales/zh-CN'

type Locale = 'zh-CN' | 'en-US'

const savedLocale = localStorage.getItem('pigeonoj.locale')
const initialLocale: Locale = savedLocale === 'en-US' ? 'en-US' : 'zh-CN'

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

// 英文按需加载；首屏挂载前即确定语言，不让中文回退进入弹窗或命令式确认文案。
export async function restoreLocale(): Promise<void> {
  if (initialLocale === 'en-US') {
    try {
      await loadLocaleMessages('en-US')
      i18n.global.locale.value = 'en-US'
    } catch {
      // 首屏语言包获取失败时使用内置中文，保留偏好，下次仍可重试英文。
    }
  }
  document.documentElement.lang = i18n.global.locale.value
}

let localeRequest = 0
export async function setLocale(locale: Locale): Promise<void> {
  const request = ++localeRequest
  await loadLocaleMessages(locale)
  if (request !== localeRequest) return
  i18n.global.locale.value = locale
  document.documentElement.lang = locale
  localStorage.setItem('pigeonoj.locale', locale)
  window.dispatchEvent(new Event('pigeonoj:locale-change'))
}
