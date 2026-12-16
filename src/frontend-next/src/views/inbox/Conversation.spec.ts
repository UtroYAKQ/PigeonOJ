import type { Editor } from '@tiptap/core'
import { createApp, nextTick } from 'vue'
import { describe, expect, it, vi } from 'vitest'

vi.mock('@/api/files', () => ({ uploadImage: vi.fn() }))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/api/inbox', () => ({
  inbox: { history: vi.fn(), send: vi.fn(), mark: vi.fn(), block: vi.fn() },
}))
vi.mock('@/api/users', () => ({ followUser: vi.fn(), unfollowUser: vi.fn() }))
vi.mock('@/components/common/UserProfileLink.vue', () => ({
  default: { template: '<span><slot /></span>' },
}))
vi.mock('@/components/common/BaseAvatar.vue', () => ({ default: { template: '<span />' } }))
vi.mock('@/components/community/ReportDialog.vue', () => ({ default: { template: '<span />' } }))
vi.mock('@/components/ui/dropdown-menu', () => ({
  DropdownMenu: { template: '<div><slot /></div>' },
  DropdownMenuTrigger: { template: '<div><slot /></div>' },
  DropdownMenuContent: { template: '<div><slot /></div>' },
  DropdownMenuSeparator: { template: '<hr />' },
  DropdownMenuItem: {
    props: ['disabled', 'variant'],
    emits: ['select'],
    template:
      '<button :disabled="disabled" :data-variant="variant" @click="$emit(\'select\')"><slot /></button>',
  },
}))
vi.mock('@/utils/feedback', () => ({ message: { error: vi.fn() }, confirmDialog: vi.fn() }))
vi.mock('@/utils/format', () => ({ formatDateTime: () => '' }))

import { inbox } from '@/api/inbox'
import { followUser, unfollowUser } from '@/api/users'
import { confirmDialog } from '@/utils/feedback'
import Conversation from './Conversation.vue'

const state = {
  blocked: false,
  waiting_reply: false,
  is_following: false,
  is_followed_by: false,
}

describe('Conversation', () => {
  it('shows the peer preview and composer frame while history loads', async () => {
    const peer = { id: 'peer', nickname: 'Bird', avatar_url: null }
    let release!: () => void
    const gate = new Promise<void>((resolve) => {
      release = resolve
    })
    vi.mocked(inbox.history).mockImplementation(async () => {
      await gate
      return { peer, ...state, items: [] }
    })
    const host = document.createElement('div')
    const app = createApp(Conversation, { peer: peer.id, preview: peer })
    document.body.append(host)
    app.mount(host)
    try {
      expect(host.querySelector('[role="status"]')?.textContent).toContain('common.loading')
      expect(host.textContent).toContain('Bird')
      expect(host.textContent).toContain('inbox.placeholder')
      expect(host.querySelector('button[aria-label="action.more"]')?.hasAttribute('disabled')).toBe(
        true,
      )
      release()
      await vi.waitFor(() => expect(host.querySelector('[role="status"]')).toBeNull())
      expect(host.textContent).toContain('inbox.start')
    } finally {
      app.unmount()
      host.remove()
    }
  })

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
      .mockResolvedValueOnce({ peer, ...state, items: [first] })
      .mockResolvedValue({ peer, ...state, items: [second] })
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

  it('offers follow and block actions in the more menu', async () => {
    const peer = { id: 'peer', nickname: 'Bird', avatar_url: null }
    vi.mocked(inbox.history).mockResolvedValue({
      peer,
      ...state,
      is_followed_by: true,
      items: [],
    })
    vi.mocked(followUser).mockResolvedValue({
      is_following: true,
      is_followed_by: true,
      followers_count: 1,
      following_count: 1,
    })
    vi.mocked(unfollowUser).mockResolvedValue({
      is_following: false,
      is_followed_by: true,
      followers_count: 1,
      following_count: 1,
    })
    vi.mocked(confirmDialog).mockResolvedValue(true)
    vi.mocked(inbox.block).mockResolvedValue(undefined as never)
    const host = document.createElement('div')
    const app = createApp(Conversation, { peer: peer.id })
    document.body.append(host)
    app.mount(host)
    const button = (label: string) =>
      Array.from(host.querySelectorAll('button')).find(
        (item) => item.textContent?.trim() === label,
      )!
    try {
      await vi.waitFor(() => expect(host.textContent).toContain('inbox.start'))
      expect(button('social.followBack')).toBeTruthy()
      expect(button('social.unfollow')).toBeUndefined()
      expect(button('inbox.block').getAttribute('data-variant')).toBe('destructive')
      button('social.followBack').click()
      await vi.waitFor(() => expect(followUser).toHaveBeenCalledWith('peer'))
      await vi.waitFor(() => expect(button('social.unfollow')).toBeTruthy())
      button('social.unfollow').click()
      await vi.waitFor(() => expect(unfollowUser).toHaveBeenCalledWith('peer'))
      await vi.waitFor(() => expect(button('social.followBack')).toBeTruthy())
      button('inbox.block').click()
      await vi.waitFor(() => expect(confirmDialog).toHaveBeenCalled())
      await vi.waitFor(() => expect(inbox.block).toHaveBeenCalledWith('peer', true))
      await vi.waitFor(() => expect(button('inbox.unblock')).toBeTruthy())
      expect(button('inbox.unblock').getAttribute('data-variant')).toBe('default')
    } finally {
      app.unmount()
      host.remove()
    }
  })
})
