import { createApp, h, nextTick } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import type { LanguageRatio } from '@/api/admin'

const { languageRatios, message } = vi.hoisted(() => ({
  languageRatios: vi.fn(),
  message: { success: vi.fn(), error: vi.fn() },
}))
vi.mock('@/api/admin', () => ({ languageRatios }))
vi.mock('@/utils/feedback', () => ({ message }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))

import LanguageRatios from './LanguageRatios.vue'

describe('LanguageRatios', () => {
  it('keeps the system baseline read-only and saves only changed language factors', async () => {
    let server: LanguageRatio[] = [
      { language: 'cpp17', time_ratio: 1, memory_ratio: 1 },
      { language: 'java21', time_ratio: 2, memory_ratio: 2 },
    ]
    languageRatios.mockReset()
    languageRatios.mockImplementation(async (rows?: LanguageRatio[]) => {
      if (rows) {
        const updates = new Map(rows.map(row => [row.language, { ...row }]))
        server = server.map(row => updates.get(row.language) ?? row)
      }
      return structuredClone(server)
    })
    const host = document.createElement('div')
    document.body.append(host)
    const app = createApp({ render: () => h(LanguageRatios) })
    app.mount(host)
    try {
      expect(languageRatios).not.toHaveBeenCalled()
      host.querySelector('button')!.click()
      await vi.waitFor(() => expect(document.querySelectorAll('[role=dialog] input[type=number]')).toHaveLength(4))
      const dialog = document.querySelector<HTMLElement>('[role=dialog]')!
      const button = dialog.querySelector<HTMLButtonElement>('button[type=submit]')!
      expect(button.disabled).toBe(true)
      expect(dialog.querySelector('tbody tr')?.textContent).toContain('config.baseline')
      expect(dialog.querySelector('tbody tr')?.querySelector('input')).toBeNull()
      const input = dialog.querySelector<HTMLInputElement>('input[aria-label="cpp17 config.timeRatio"]')!
      input.value = '2.5'
      input.dispatchEvent(new Event('input', { bubbles: true }))
      await nextTick()
      expect(button.disabled).toBe(false)
      input.value = '1'
      input.dispatchEvent(new Event('input', { bubbles: true }))
      await nextTick()
      expect(button.disabled).toBe(true)
      input.value = '2.5'
      input.dispatchEvent(new Event('input', { bubbles: true }))
      await nextTick()
      // Simulate a different admin saving Java while this dialog is still open.
      server[1] = { language: 'java21', time_ratio: 3, memory_ratio: 2 }
      expect(button.disabled).toBe(false)
      dialog.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
      await vi.waitFor(() => expect(document.querySelector('[role=dialog]')).toBeNull())
      expect(languageRatios).toHaveBeenNthCalledWith(2, [{ language: 'cpp17', time_ratio: 2.5, memory_ratio: 1 }])
      expect(server[1]).toEqual({ language: 'java21', time_ratio: 3, memory_ratio: 2 })
      expect(message.success).toHaveBeenCalledWith('config.ratiosSaved')
    } finally {
      app.unmount()
      host.remove()
    }
  })
})
