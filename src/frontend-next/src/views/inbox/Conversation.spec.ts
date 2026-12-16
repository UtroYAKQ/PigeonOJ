import type { Editor } from '@tiptap/core'
import { createApp, nextTick } from 'vue'
import { describe, expect, it, vi } from 'vitest'

vi.mock('@/api/files', () => ({ uploadImage: vi.fn() }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/api/inbox', () => ({ inbox: { history: vi.fn(), send: vi.fn(), mark: vi.fn() } }))
vi.mock('@/components/common/UserProfileLink.vue', () => ({
  default: { template: '<span><slot /></span>' },
}))
vi.mock('@/components/common/BaseAvatar.vue', () => ({ default: { template: '<span />' } }))
vi.mock('@/components/community/ReportDialog.vue', () => ({ default: { template: '<span />' } }))
vi.mock('@/utils/feedback', () => ({ message: { error: vi.fn() } }))
vi.mock('@/utils/format', () => ({ formatDateTime: () => '' }))

import { inbox } from '@/api/inbox'
import Conversation from './Conversation.vue'

describe('Conversation', () => {
  it('escapes raw HTML, marks only loaded messages and preserves IME and multiline input', async () => {
    const peer = { id: 'peer', nickname: 'Bird', avatar_url: null }
    const first = {
      image_count: 0,
      sender_id: 'peer',
      id: 'one',
      content: '<b>text</b>',
      created_at: '',
    }
    const second = { ...first, sender_id: 'self', id: 'two', content: 'reply' }
    vi.mocked(inbox.history)
      .mockResolvedValueOnce({ peer, blocked: false, waiting_reply: false, items: [first] })
      .mockResolvedValue({ peer, blocked: false, waiting_reply: false, items: [second] })
    vi.mocked(inbox.send).mockResolvedValue(second)
    const host = document.createElement('div')
    const app = createApp(Conversation, { peer: peer.id })
    document.body.append(host)
    app.mount(host)
    try {
      expect(host.querySelector('[role="status"]')).not.toBeNull()
      await vi.waitFor(() => expect(inbox.mark).toHaveBeenCalledWith('one'))
      expect(host.querySelector('[role="status"]')).toBeNull()
      expect(host.textContent).toContain(first.content)
      expect(host.querySelector('b')).toBeNull()
      const input = host.querySelector<HTMLElement & { editor: Editor }>('.tiptap')!
      const editor = input.editor
      editor.commands.setContent('abc')
      editor.commands.setTextSelection({ from: 2, to: 3 })
      const trigger = host.querySelector<HTMLButtonElement>('button[aria-controls]')!
      const panel = document.getElementById(trigger.getAttribute('aria-controls')!)!
      const firstEmoji = panel.querySelector('button')!
      trigger.click()
      await nextTick()
      expect(trigger.getAttribute('aria-expanded')).toBe('true')
      firstEmoji.click()
      await nextTick()
      expect(editor.getText()).toBe('a😀c')
      expect(editor.state.selection.from).toBe(4)
      expect(trigger.getAttribute('aria-expanded')).toBe('false')
      trigger.click()
      await nextTick()
      expect(panel.querySelector('button')).toBe(firstEmoji)
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
      await nextTick()
      expect(trigger.getAttribute('aria-expanded')).toBe('false')
      editor.commands.setContent('reply')
      await nextTick()
      function enter(options: KeyboardEventInit = {}) {
        input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', ...options }))
      }
      enter({ isComposing: true })
      enter({ shiftKey: true })
      expect(inbox.send).not.toHaveBeenCalled()
      editor.commands.setContent('reply')
      enter()
      await vi.waitFor(() => expect(inbox.history).toHaveBeenCalledWith('peer', 'one'))
      expect(inbox.send).toHaveBeenCalledWith('peer', 'reply', [])
      await vi.waitFor(() => expect(editor.isEmpty).toBe(true))
    } finally {
      app.unmount()
      host.remove()
    }
  })
})
