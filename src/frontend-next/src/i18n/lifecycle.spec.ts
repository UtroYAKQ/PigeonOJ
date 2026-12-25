import { afterEach, expect, it, vi } from 'vitest'

const preference = 'pigeonoj.locale'

afterEach(() => {
  localStorage.removeItem(preference)
  document.documentElement.lang = 'zh-CN'
  vi.doUnmock('./locales/en-US')
  vi.resetModules()
})

it('restores English only once its messages are available', async () => {
  localStorage.setItem(preference, 'en-US')
  const { i18n, restoreLocale } = await import('./index')
  await restoreLocale()
  expect(i18n.global.availableLocales).toContain('en-US')
  expect(i18n.global.locale.value).toBe('en-US')
  expect(document.documentElement.lang).toBe('en-US')
})

it('boots in Chinese if loading English fails without overwriting the saved preference', async () => {
  vi.doMock('./locales/en-US', () => { throw new Error('offline') })
  localStorage.setItem(preference, 'en-US')
  const { i18n, restoreLocale } = await import('./index')
  await restoreLocale()
  expect(i18n.global.availableLocales).not.toContain('en-US')
  expect(i18n.global.locale.value).toBe('zh-CN')
  expect(document.documentElement.lang).toBe('zh-CN')
  expect(localStorage.getItem(preference)).toBe('en-US')
})

it('ignores an older English switch that finishes after a Chinese selection', async () => {
  let release!: () => void
  const gate = new Promise<void>((resolve) => { release = resolve })
  vi.doMock('./locales/en-US', async (importOriginal) => {
    await gate
    return importOriginal<typeof import('./locales/en-US')>()
  })
  const { i18n, setLocale } = await import('./index')
  const older = setLocale('en-US')
  await setLocale('zh-CN')
  release()
  await older
  expect(i18n.global.locale.value).toBe('zh-CN')
  expect(localStorage.getItem(preference)).toBe('zh-CN')
})
