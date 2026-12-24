import { createApp, h } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import { TooltipProvider } from '@/components/ui/tooltip'
import { i18n } from '@/i18n'
import { copyToClipboard } from '@/utils/clipboard'
import { message } from '@/utils/feedback'
import CompactId from './CompactId.vue'

vi.mock('@/utils/clipboard', () => ({ copyToClipboard: vi.fn() }))
vi.mock('@/utils/feedback', () => ({ message: { success: vi.fn(), error: vi.fn() } }))

function mount(value: string | null, prefix = '') {
  const host = document.createElement('div')
  document.body.append(host)
  const onClick = vi.fn()
  const onKeydown = vi.fn()
  const app = createApp({
    render: () => h(TooltipProvider, null, {
      default: () => h('div', { onClick, onKeydown }, [h(CompactId, { value, prefix })]),
    }),
  }).use(i18n)
  app.mount(host)
  return { host, onClick, onKeydown, close: () => { app.unmount(); host.remove() } }
}

describe('CompactId', () => {
  it.each([
    ['a10f6ad5-3148-4899-a675-df81ff35e1ba', 'a10f6ad5'],
    ['0123456789abcdef', '01234567'],
    ['0123456789abcdef0123456789abcdef', '01234567'],
    ['node-103', 'node-103'],
  ])('displays %s as %s and copies the original without triggering its row', async (full, short) => {
    vi.clearAllMocks()
    vi.mocked(copyToClipboard).mockResolvedValue(true)
    const { host, onClick, onKeydown, close } = mount(full, '#')
    try {
      const button = host.querySelector('button')!
      expect(button.textContent).toBe('#' + short)
      expect(button.getAttribute('aria-label')).toContain(full)
      button.focus()
      await vi.waitFor(() => {
        expect(document.body.querySelector('[data-slot=tooltip-content]')?.textContent).toContain(full)
      })
      button.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
      button.click()
      await vi.waitFor(() => expect(message.success).toHaveBeenCalledTimes(1))
      expect(copyToClipboard).toHaveBeenCalledExactlyOnceWith(full)
      expect(onClick).not.toHaveBeenCalled()
      expect(onKeydown).not.toHaveBeenCalled()
    } finally { close() }
  })

  it('keeps an empty value non-interactive', () => {
    const { host, close } = mount(null)
    try {
      expect(host.textContent).toBe('—')
      expect(host.querySelector('button')).toBeNull()
    } finally { close() }
  })
})
