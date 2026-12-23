import { createApp } from 'vue'
import { expect, it, vi } from 'vitest'
import SelectContent from './SelectContent.vue'

vi.mock('reka-ui', async (original) => ({
  ...(await original<typeof import('reka-ui')>()),
  SelectPortal: { template: '<slot />' },
  SelectContent: { template: '<div data-menu><slot /></div>' },
  SelectViewport: { template: '<div data-viewport><slot /></div>' },
}))

it('anchors ordinary selects below the trigger and aligns the start edges', () => {
  const host = document.createElement('div')
  const app = createApp(SelectContent)
  app.mount(host)
  try {
    const menu = host.querySelector('[data-menu]')
    expect(menu?.getAttribute('position')).toBe('popper')
    expect(menu?.getAttribute('align')).toBe('start')
    expect(menu?.getAttribute('side')).toBe('bottom')
    expect(host.querySelector('[data-viewport]')?.getAttribute('data-position')).toBe('popper')
  } finally {
    app.unmount()
  }
})
