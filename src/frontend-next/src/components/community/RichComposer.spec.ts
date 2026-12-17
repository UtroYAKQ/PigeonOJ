import { createApp, nextTick } from 'vue'
import { it, vi, expect } from 'vitest'
import { uploadImage } from '@/api/files'
import RichComposer from './RichComposer.vue'
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/api/files', () => ({ uploadImage: vi.fn() }))
vi.mock('@/utils/feedback', () => ({ message: { error: vi.fn(), warning: vi.fn() } }))
it('keeps private pasted files local until sending and serializes image positions', async () => {
  const host = document.createElement('div')
  document.body.append(host)
  const send = vi.fn()
  const app = createApp(RichComposer, {
    busy: false,
    privateMessage: true,
    placeholder: 'text',
    label: 'send',
    onSend: send,
  })
  const revokeObjectURL = vi.fn()
  vi.stubGlobal(
    'URL',
    class extends URL {
      static createObjectURL = () => 'blob:local-preview'
      static revokeObjectURL = revokeObjectURL
    },
  )
  try {
    app.mount(host)
    await vi.waitFor(() => expect(host.querySelector('.tiptap')).not.toBeNull())
    expect(host.querySelector('button[aria-label="editor.bold"]')).toBeNull()
    expect(host.querySelector('button[aria-label="editor.italic"]')).toBeNull()
    expect(host.querySelector('button[aria-label="editor.inlineCode"]')).toBeNull()
    expect(host.querySelector('button[aria-label="community.comment.image"]')).not.toBeNull()
    const file = new File(['image'], 'a.png', { type: 'image/png' })
    const paste = new Event('paste', { bubbles: true, cancelable: true })
    Object.defineProperty(paste, 'clipboardData', { value: { files: [file] } })
    host.querySelector('.tiptap')!.dispatchEvent(paste)
    await nextTick()
    expect(uploadImage).not.toHaveBeenCalled()
    expect(host.querySelector('img[src]')?.getAttribute('src')).toBe('blob:local-preview')
    Array.from(host.querySelectorAll('button'))
      .find((b) => b.textContent?.trim() === 'send')!
      .click()
    expect(send).toHaveBeenCalledWith('![image](attachment:0)', [file])
  } finally {
    app.unmount()
    host.remove()
    vi.unstubAllGlobals()
  }
  expect(revokeObjectURL).toHaveBeenCalledWith('blob:local-preview')
})

it('shows emoji, image and publish without formatting buttons for comments and replies', async () => {
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp(RichComposer, { busy: false, placeholder: 'text', label: 'send' })
  try {
    app.mount(host)
    await vi.waitFor(() => expect(host.querySelector('.tiptap')).not.toBeNull())
    expect(host.querySelector('button[aria-label="community.comment.emoji"]')).not.toBeNull()
    expect(host.querySelector('button[aria-label="community.comment.image"]')).not.toBeNull()
    expect(Array.from(host.querySelectorAll('button')).some((b) => b.textContent?.trim() === 'send')).toBe(true)
    for (const label of ['editor.bold', 'editor.italic', 'editor.inlineCode']) {
      expect(host.querySelector(`button[aria-label="${label}"]`)).toBeNull()
    }
  } finally {
    app.unmount()
    host.remove()
  }
})
