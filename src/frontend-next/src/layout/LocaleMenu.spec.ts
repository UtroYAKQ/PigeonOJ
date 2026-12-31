import { createApp, h, nextTick } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { TooltipProvider } from '@/components/ui/tooltip'
import { i18n, LOCALE_STORAGE_KEY, setLocale } from '@/i18n'
import LocaleMenu from './LocaleMenu.vue'

let unmount: (() => void) | undefined

beforeEach(async () => {
  localStorage.clear()
  await setLocale('zh-CN')
})

afterEach(() => {
  unmount?.()
  unmount = undefined
})

describe('LocaleMenu', () => {
  it('uses an icon-only accessible trigger and preserves the language selection', async () => {
    const root = document.createElement('div')
    document.body.append(root)
    const app = createApp({ render: () => h(TooltipProvider, null, () => h(LocaleMenu)) })
      .use(i18n)
    app.mount(root)
    unmount = () => {
      app.unmount()
      root.remove()
    }
    const trigger = root.querySelector('button')!
    expect(trigger.getAttribute('data-size')).toBe('icon-sm')
    expect(trigger.getAttribute('aria-label')).toBe('语言')
    expect(trigger.textContent?.trim()).toBe('')
    trigger.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    await vi.waitFor(() => expect(document.querySelectorAll('[role="menuitem"]').length).toBe(2))
    const items = [...document.querySelectorAll<HTMLElement>('[role="menuitem"]')]
    expect(items[0].querySelector('svg')).not.toBeNull()
    items[1].click()
    await vi.waitFor(() => expect(i18n.global.locale.value).toBe('en-US'))
    expect(localStorage.getItem(LOCALE_STORAGE_KEY)).toBe('en-US')
    await nextTick()
    expect(trigger.getAttribute('aria-label')).toBe('Language')
  })
})
