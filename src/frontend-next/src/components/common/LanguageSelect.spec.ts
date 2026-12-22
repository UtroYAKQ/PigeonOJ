import { createApp, nextTick } from 'vue'
import { describe, expect, it, vi } from 'vitest'

vi.mock('@/components/ui/select', () => ({
  Select: { template: '<div><slot /></div>' },
  SelectTrigger: { template: '<button><slot /></button>' },
  SelectValue: { template: '<span />' },
  SelectContent: {
    props: ['position', 'align', 'side'],
    template:
      '<div data-menu :data-position="position" :data-align="align" :data-side="side"><slot /></div>',
  },
  SelectItem: { template: '<div data-item><slot /></div>' },
}))

import LanguageSelect from './LanguageSelect.vue'

describe('LanguageSelect', () => {
  it('anchors the language menu to the trigger, independent of the selected option', async () => {
    const host = document.createElement('div')
    const app = createApp(LanguageSelect, { modelValue: 'php8.3', scope: 'default' })
    app.mount(host)
    try {
      await nextTick()
      const menu = host.querySelector('[data-menu]')
      expect(menu?.getAttribute('data-position')).toBe('popper')
      expect(menu?.getAttribute('data-align')).toBe('start')
      expect(menu?.getAttribute('data-side')).toBe('bottom')
      expect(
        [...host.querySelectorAll('[data-item]')].map((item) => item.textContent?.trim()),
      ).toEqual(['C++17', 'Python 3.12', 'Java 21', 'PHP 8.3'])
    } finally {
      app.unmount()
    }
  })
})
