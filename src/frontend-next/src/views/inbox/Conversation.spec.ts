import { createApp, nextTick } from 'vue'
import { describe, expect, it, vi } from 'vitest'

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
  it('renders plain text, marks only loaded messages and preserves IME and multiline input', async () => {
    const peer = { id: 'peer', nickname: 'Bird', avatar_url: null }
    const first = { sender_id: 'peer', id: 'one', content: '<b>text</b>', created_at: '' }
    const second = { ...first, sender_id: 'self', id: 'two', content: 'reply' }
    vi.mocked(inbox.history)
      .mockResolvedValueOnce({ peer, blocked: false, items: [first] })
      .mockResolvedValue({ peer, blocked: false, items: [second] })
    vi.mocked(inbox.send).mockResolvedValue(second)
    const host = document.createElement('div')
    const app = createApp(Conversation, { peer: peer.id })
    app.mount(host)
    try {
      await vi.waitFor(() => expect(inbox.mark).toHaveBeenCalledWith('one'))
      expect(host.textContent).toContain(first.content)
      expect(host.querySelector('b')).toBeNull()
      const input = host.querySelector('textarea')!
      input.value = 'a-b'
      input.dispatchEvent(new Event('input'))
      await nextTick()
      input.setSelectionRange(1, 2)
      const trigger = host.querySelector<HTMLButtonElement>('button[aria-controls]')!
      const panel = document.getElementById(trigger.getAttribute('aria-controls')!)!
      const firstEmoji = panel.querySelector('button')!
      trigger.click()
      await nextTick()
      expect(trigger.getAttribute('aria-expanded')).toBe('true')
      firstEmoji.click()
      await nextTick()
      expect(input.value).toBe('a😀b')
      expect(input.selectionStart).toBe(3)
      expect(trigger.getAttribute('aria-expanded')).toBe('false')
      trigger.click()
      await nextTick()
      expect(panel.querySelector('button')).toBe(firstEmoji)
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
      await nextTick()
      expect(trigger.getAttribute('aria-expanded')).toBe('false')
      input.value = 'reply'
      input.dispatchEvent(new Event('input'))
      await nextTick()
      function enter(options: KeyboardEventInit = {}) {
        input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', ...options }))
      }
      enter({ isComposing: true })
      enter({ shiftKey: true })
      expect(inbox.send).not.toHaveBeenCalled()
      enter()
      await vi.waitFor(() => expect(inbox.history).toHaveBeenCalledWith('peer', 'one'))
      expect(inbox.send).toHaveBeenCalledWith('peer', 'reply')
      await vi.waitFor(() => expect(input.value).toBe(''))
    } finally {
      app.unmount()
    }
  })
})
