import { createApp, h, nextTick, ref } from 'vue'
import { describe, expect, it, vi } from 'vitest'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/i18n', () => ({ i18n: { global: { t: (key: string) => key } } }))

import ConfigValueEditor from './ConfigValueEditor.vue'
import { EMAIL_TEMPLATE_KEY } from './config-meta'

describe('email HTML template editor preview', () => {
  it('defers initial preview, batches edits, retains the preview panel and keeps the iframe sandboxed', async () => {
    vi.useFakeTimers()
    const text = ref('<p>{code}</p>')
    const host = document.createElement('div')
    document.body.append(host)
    const app = createApp({
      render: () => h(ConfigValueEditor, { kind: 'multiline', configKey: EMAIL_TEMPLATE_KEY, modelValue: text.value }),
    })
    app.mount(host)
    try {
      expect(host.querySelector('textarea')).not.toBeNull()
      expect(host.querySelector('iframe')).toBeNull()
      vi.advanceTimersByTime(249)
      await nextTick()
      expect(host.querySelector('iframe')).toBeNull()
      vi.advanceTimersByTime(1)
      await nextTick()
      const iframe = host.querySelector('iframe')!
      expect(iframe.getAttribute('sandbox')).toBe('')
      const initial = iframe.getAttribute('srcdoc')
      expect(initial).not.toContain('{code}')
      text.value = '<p>first edit</p>'
      await nextTick()
      vi.advanceTimersByTime(150)
      text.value = '<p>final edit</p>'
      await nextTick()
      vi.advanceTimersByTime(249)
      await nextTick()
      expect(iframe.getAttribute('srcdoc')).toBe(initial)
      vi.advanceTimersByTime(1)
      await nextTick()
      expect(iframe.getAttribute('srcdoc')).toBe('<p>final edit</p>')
      text.value = ''
      await nextTick()
      vi.advanceTimersByTime(250)
      await nextTick()
      expect(host.querySelector('iframe')).toBe(iframe)
      expect(iframe.getAttribute('srcdoc')).toBe('')
    } finally {
      app.unmount()
      host.remove()
      vi.useRealTimers()
    }
  })
})
