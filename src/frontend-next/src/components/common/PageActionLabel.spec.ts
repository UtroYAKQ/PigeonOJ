import { createApp, h, nextTick, ref } from 'vue'
import { describe, expect, it } from 'vitest'
import PageActionLabel from './PageActionLabel.vue'

describe('PageActionLabel', () => {
  it('retains its original label and width-bearing element while showing only the active spinner', async () => {
    const loading = ref(false)
    const host = document.createElement('div')
    const app = createApp({ render: () => h(PageActionLabel, { loading: loading.value }, () => '保存') })
    app.mount(host)
    try {
      const label = host.querySelector('span > span')!
      expect(label.textContent).toBe('保存')
      expect(label.classList.contains('opacity-0')).toBe(false)
      expect(host.querySelector('svg')).toBeNull()
      loading.value = true
      await nextTick()
      expect(host.querySelector('span > span')).toBe(label)
      expect(label.textContent).toBe('保存')
      expect(label.classList.contains('opacity-0')).toBe(true)
      expect(host.querySelector('svg')?.getAttribute('aria-hidden')).toBe('true')
      loading.value = false
      await nextTick()
      expect(label.classList.contains('opacity-0')).toBe(false)
      expect(host.querySelector('svg')).toBeNull()
    } finally {
      app.unmount()
    }
  })
})
