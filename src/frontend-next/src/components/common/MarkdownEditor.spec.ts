import { createApp, h, nextTick, ref } from 'vue'
import { describe, expect, it, vi } from 'vitest'

import { i18n } from '@/i18n'
import MarkdownEditor from './MarkdownEditor.vue'
import { uploadImage } from '@/api/files'

vi.mock('@/api/files', () => ({ uploadImage: vi.fn() }))
vi.mock('@/utils/feedback', () => ({
  message: { loading: () => ({ destroy: vi.fn() }), error: vi.fn() },
}))

describe('MarkdownEditor', () => {
  it('does not submit a surrounding form when editing or toggling preview', () => {
    const onSubmit = vi.fn()
    const host = document.createElement('div')
    document.body.appendChild(host)

    const app = createApp({
      render: () =>
        h(
          'form',
          {
            onSubmit: (event: Event) => {
              event.preventDefault()
              onSubmit()
            },
          },
          [h(MarkdownEditor, { modelValue: '' })],
        ),
    })
    app.use(i18n)
    app.mount(host)

    const buttons = [...host.querySelectorAll('button')]
    expect(buttons.length).toBeGreaterThan(0)
    expect(buttons.every((button) => button.type === 'button')).toBe(true)

    buttons[buttons.length - 1]!.click()
    expect(onSubmit).not.toHaveBeenCalled()

    app.unmount()
    host.remove()
  })
})


it('exposes a shared tooltip trigger for every toolbar icon in both modes', async () => {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp({ render: () => h(MarkdownEditor, { modelValue: '$x$' }) })
  app.use(i18n)
  try {
    app.mount(host)
    const buttons = [...host.querySelectorAll('button')]
    expect(buttons).toHaveLength(12)
    for (const button of buttons) {
      expect(button.hasAttribute('aria-label')).toBe(true)
      expect(button.getAttribute('data-state')).toBe('closed')
      expect(button.hasAttribute('title')).toBe(false)
    }
    buttons[0]!.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, pointerType: 'mouse' }))
    await vi.waitFor(() => {
      const content = document.body.querySelector('[data-slot="tooltip-content"]')
      expect(content?.textContent).toContain(buttons[0]!.getAttribute('aria-label'))
    })
    buttons[0]!.dispatchEvent(new PointerEvent('pointerleave', { bubbles: true, pointerType: 'mouse' }))
    expect(host.querySelector('.markdown')).toBeNull()
    const toggle = buttons.at(-1)!
    const before = toggle.getAttribute('aria-label')
    toggle.click()
    await nextTick()
    expect(toggle.getAttribute('aria-label')).not.toBe(before)
    expect(host.querySelector('.katex')).toBeTruthy()
  } finally {
    app.unmount()
    host.remove()
  }
})


it('inserts an uploaded image exactly once, without a stray filename', async () => {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const content = ref('before after')
  const app = createApp({
    render: () => h(MarkdownEditor, {
      modelValue: content.value,
      'onUpdate:modelValue': (value: string) => { content.value = value },
    }),
  })
  app.use(i18n)
  try {
    vi.mocked(uploadImage).mockResolvedValue({ url: '/api/v1/files/demo.png' } as Awaited<ReturnType<typeof uploadImage>>)
    app.mount(host)
    const textarea = host.querySelector('textarea')!
    textarea.setSelectionRange(7, 7)
    const input = host.querySelector<HTMLInputElement>('input[type=file]')!
    Object.defineProperty(input, 'files', { value: [new File(['x'], 'a[b].png', { type: 'image/png' })] })
    input.dispatchEvent(new Event('change'))
    await vi.waitFor(() => expect(content.value).toBe('before ![a\\[b\\].png](/api/v1/files/demo.png)after'))
    expect(uploadImage).toHaveBeenCalledTimes(1)
    await nextTick()
    expect(textarea.selectionStart).toBe(content.value.indexOf('after'))
  } finally {
    app.unmount()
    host.remove()
  }
})
