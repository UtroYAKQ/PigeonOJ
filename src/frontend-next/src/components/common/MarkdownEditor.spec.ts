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
    expect(buttons).toHaveLength(13)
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

it('keeps fixed edit and preview content heights equal while retaining long content in a scrollable region', async () => {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const source = Array.from({ length: 40 }, (_, i) => `段落 ${i + 1}：长正文和公式 $x^2$。`).join('\n\n')
  const app = createApp({
    render: () => h(MarkdownEditor, { modelValue: source, fixedHeight: '420px', enableHtml: true }),
  }).use(i18n)
  app.mount(host)
  try {
    const editor = host.querySelector('textarea')!
    expect(editor.style.height).toBe('420px')
    expect(editor.classList.contains('resize-none')).toBe(true)
    expect(editor.classList.contains('overflow-y-auto')).toBe(true)
    const toggle = [...host.querySelectorAll('button')].at(-1)!
    toggle.click()
    await nextTick()
    const preview = host.querySelector('.markdown')?.parentElement
    expect(preview?.style.height).toBe(editor.style.height)
    expect(preview?.classList.contains('overflow-auto')).toBe(true)
    expect(preview?.textContent).toContain('段落 40')
    expect(editor.style.display).toBe('none')
    toggle.click()
    await nextTick()
    expect(editor.value).toBe(source)
    expect(editor.style.height).toBe('420px')
  } finally {
    app.unmount()
    host.remove()
  }
})

it.each([
  { fill: false, fixedHeight: undefined, minHeight: '180px', expectedMin: '180px' },
  { fill: true, fixedHeight: '420px', minHeight: '180px', expectedMin: '' },
])('preserves normal resizing / fill behavior outside the fixed-height form: $fill', async (options) => {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp({
    render: () => h(MarkdownEditor, {
      modelValue: 'preview content', fill: options.fill, fixedHeight: options.fixedHeight, minHeight: options.minHeight,
    }),
  }).use(i18n)
  app.mount(host)
  try {
    const editor = host.querySelector('textarea')!
    expect(editor.style.height).toBe('')
    expect(editor.style.minHeight).toBe(options.expectedMin)
    expect(editor.classList.contains('resize-y')).toBe(!options.fill)
    expect(editor.classList.contains('flex-1')).toBe(options.fill)
    const toggle = [...host.querySelectorAll('button')].at(-1)!
    toggle.click()
    await nextTick()
    const preview = host.querySelector('.markdown')?.parentElement
    expect(preview?.style.height).toBe('')
    expect(preview?.style.minHeight).toBe(options.expectedMin)
    expect(preview?.classList.contains('flex-1')).toBe(options.fill)
  } finally {
    app.unmount()
    host.remove()
  }
})


it('indents the paragraph from the toolbar, preserves selection, and renders it without a code block', async () => {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const content = ref('first paragraph\n\n    indented code')
  const app = createApp({
    render: () => h(MarkdownEditor, {
      modelValue: content.value,
      'onUpdate:modelValue': (value: string) => { content.value = value },
    }),
  }).use(i18n)
  app.mount(host)
  try {
    const textarea = host.querySelector('textarea')!
    const button = [...host.querySelectorAll('button')].find((item) =>
      ['First-line indent', '首行缩进'].includes(item.getAttribute('aria-label') ?? ''),
    )!
    textarea.setSelectionRange(6, 15)
    button.click()
    await nextTick()
    expect(content.value).toBe('\u3000\u3000first paragraph\n\n    indented code')
    expect(textarea.value.slice(textarea.selectionStart, textarea.selectionEnd)).toBe('paragraph')
    button.click()
    await nextTick()
    expect(content.value).toBe('\u3000\u3000first paragraph\n\n    indented code')
    textarea.setSelectionRange(content.value.length, content.value.length)
    button.click()
    await nextTick()
    expect(content.value).toBe('\u3000\u3000first paragraph\n\n    indented code')
    const toggle = [...host.querySelectorAll('button')].at(-1)!
    toggle.click()
    await nextTick()
    expect(button.disabled).toBe(true)
    expect(host.querySelector('.markdown p')?.textContent).toBe('\u3000\u3000first paragraph')
    expect(host.querySelectorAll('.markdown pre')).toHaveLength(1)
  } finally {
    app.unmount()
    host.remove()
  }
})
