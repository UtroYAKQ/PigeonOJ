import { createApp, defineComponent, h, nextTick, ref } from 'vue'
import { createI18n } from 'vue-i18n'
import { expect, it, vi } from 'vitest'

import { TONE_TEXT_CLASSES } from '@/components/common/tone'
import zh from '@/i18n/locales/zh-CN'
import ProblemMetaBar from './ProblemMetaBar.vue'

it('distinguishes saved and unsaved problems without changing the bookmark action', async () => {
  const bookmarked = ref(false)
  const bookmarking = ref(false)
  const bookmarkable = ref(true)
  const toggleBookmark = vi.fn()
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp(defineComponent({
    setup: () => () => h(ProblemMetaBar, {
      problem: { title: '测试题', time_limit_ms: 1000, memory_limit_mb: 256 },
      bookmarkable: bookmarkable.value,
      bookmarked: bookmarked.value,
      bookmarking: bookmarking.value,
      onToggleBookmark: toggleBookmark,
    }),
  })).use(createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zh } }))
  app.mount(host)
  const button = () => host.querySelector<HTMLButtonElement>('button[aria-label="错题本"]')
  try {
    const unsavedIcon = button()?.querySelector('svg')?.innerHTML
    expect(unsavedIcon).toBeTruthy()
    expect(button()?.querySelector('svg')?.classList.contains(TONE_TEXT_CLASSES.primary)).toBe(false)
    expect(button()?.getAttribute('aria-pressed')).toBe('false')
    expect(button()?.getAttribute('data-variant')).toBe('ghost')
    button()?.click()
    expect(toggleBookmark).toHaveBeenCalledTimes(1)

    bookmarked.value = true
    await nextTick()
    expect(button()?.getAttribute('aria-pressed')).toBe('true')
    expect(button()?.getAttribute('data-variant')).toBe('ghost')
    expect(button()?.querySelector('svg')?.classList.contains(TONE_TEXT_CLASSES.primary)).toBe(true)
    expect(button()?.querySelector('svg')?.innerHTML).toBe(unsavedIcon)
    button()?.click()
    expect(toggleBookmark).toHaveBeenCalledTimes(2)

    bookmarking.value = true
    await nextTick()
    expect(button()?.getAttribute('aria-busy')).toBe('true')
    expect(button()?.disabled).toBe(true)
    button()?.click()
    expect(toggleBookmark).toHaveBeenCalledTimes(2)

    bookmarkable.value = false
    await nextTick()
    expect(button()).toBeNull()
  } finally {
    app.unmount()
    host.remove()
  }
})

it.each([
  ['private', '私有'],
  ['org_visible', '组织可见'],
  ['public', '公开'],
])('shows visibility %s only when explicitly requested in management', async (visibility, label) => {
  const showVisibility = ref(false)
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp(defineComponent({
    setup: () => () => h(ProblemMetaBar, {
      problem: {
        title: '测试题', status: 'draft', visibility, time_limit_ms: 1000, memory_limit_mb: 256,
        tags: [{ id: 'tag1', name: '动态规划' }],
      },
      showTitle: true,
      showVisibility: showVisibility.value,
      showAuthoringStatus: showVisibility.value,
    }),
  })).use(createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': zh } }))
  app.mount(host)
  const badges = () => Array.from(host.querySelectorAll('[data-slot=badge]'), (badge) => badge.textContent?.trim())
  try {
    expect(badges()).not.toContain(label)
    expect(badges()).not.toContain('草稿')
    expect(host.textContent).toContain('测试题')
    expect(host.textContent).toContain('1000 ms')
    const showTags = host.querySelector<HTMLButtonElement>('button[aria-label="展示标签"]')
    if (showTags) {
      showTags.click()
      await nextTick()
    }
    expect(host.textContent).toContain('动态规划')
    showVisibility.value = true
    await nextTick()
    expect(badges().includes(label)).toBe(visibility !== 'public')
    expect(badges()).toContain('草稿')
  } finally {
    app.unmount()
    host.remove()
  }
})
