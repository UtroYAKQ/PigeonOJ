import { createApp, h, nextTick } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import OverflowText from './OverflowText.vue'

function mount(text: string, focusable = true) {
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({ render: () => h(OverflowText, { text, focusable }) })
  app.mount(host)
  const value = host.querySelector('span')!
  return { value, close: () => { app.unmount(); host.remove() } }
}

describe('OverflowText', () => {
  it('shows an unbroken IPv6 value in the shadcn tooltip when the cell is clipped', async () => {
    const ip = '2001:db8:85a3:0000:0000:8a2e:0370:7334'
    const { value, close } = mount(ip)
    try {
      const available = vi.spyOn(value, 'clientWidth', 'get').mockReturnValue(60)
      const actual = vi.spyOn(value, 'scrollWidth', 'get').mockReturnValue(270)
      value.dispatchEvent(new Event('pointerenter'))
      await nextTick()
      expect(value.tabIndex).toBe(0)
      expect(value.hasAttribute('title')).toBe(false)
      value.focus()
      await vi.waitFor(() => {
        expect(document.body.querySelector('[data-slot=tooltip-content]')?.textContent).toContain(ip)
      })
      value.blur()
      available.mockReturnValue(300)
      actual.mockReturnValue(270)
      value.dispatchEvent(new Event('pointerenter'))
      await nextTick()
      expect(value.hasAttribute('tabindex')).toBe(false)
    } finally { close() }
  })

  it('does not add a nested tab stop inside an existing link or button', async () => {
    const { value, close } = mount('A long name', false)
    try {
      vi.spyOn(value, 'clientWidth', 'get').mockReturnValue(15)
      vi.spyOn(value, 'scrollWidth', 'get').mockReturnValue(100)
      value.dispatchEvent(new Event('pointerenter'))
      await nextTick()
      expect(value.hasAttribute('tabindex')).toBe(false)
    } finally { close() }
  })
})
