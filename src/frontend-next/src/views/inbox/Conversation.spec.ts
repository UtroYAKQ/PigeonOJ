import type { Editor } from '@tiptap/core'
import { createApp, nextTick } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/api/files', () => ({ uploadImage: vi.fn() }))
vi.mock('vue-i18n', () => ({
  useI18n: () => ({
    t: (key: string, params?: { name: string }) => (params ? key + ':' + params.name : key),
  }),
}))
vi.mock('@/api/inbox', () => ({
  inbox: { history: vi.fn(), send: vi.fn(), mark: vi.fn(), block: vi.fn() },
}))
vi.mock('@/api/users', () => ({ followUser: vi.fn(), unfollowUser: vi.fn() }))
vi.mock('@/components/common/UserProfileLink.vue', () => ({
  default: { template: '<span><slot /></span>' },
}))
vi.mock('@/components/common/BaseAvatar.vue', () => ({ default: { template: '<span />' } }))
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
vi.mock('@/components/ui/tooltip', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/components/ui/tooltip')>()),
  TooltipHint: { inheritAttrs: false, template: '<slot />' },
}))
vi.mock('@/utils/feedback', () => ({ message: { error: vi.fn() }, confirmDialog: vi.fn() }))
vi.mock('@/utils/format', () => ({ formatDateTime: () => '' }))

import { inbox, type Letter, type Person } from '@/api/inbox'
import { followUser, unfollowUser } from '@/api/users'
import { confirmDialog, message } from '@/utils/feedback'
import Conversation from './Conversation.vue'

// jsdom has no layout engine. ProseMirror reads Range geometry when the
// focused editor restores selection after a failed request.
if (!Range.prototype.getClientRects) {
  Object.defineProperty(Range.prototype, 'getClientRects', { value: () => [] })
}
if (!Range.prototype.getBoundingClientRect) {
  Object.defineProperty(Range.prototype, 'getBoundingClientRect', { value: () => new DOMRect() })
}

const state = {
  blocked: false,
  waiting_reply: false,
  is_following: false,
  is_followed_by: false,
}

describe('Conversation', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    vi.mocked(inbox.mark).mockResolvedValue(undefined)
  })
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
      expect(host.textContent).not.toContain('community.report.short')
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
      expect(inbox.send).toHaveBeenCalledWith('peer', 'reply', [], {
        clientMessageId: expect.any(String),
        replyToId: undefined,
      })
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

const peer: Person = { id: 'peer', nickname: 'Bird', avatar_url: null }
const original: Letter = {
  id: 'first',
  sender_id: peer.id,
  content: '<b>Original</b>',
  image_count: 0,
  created_at: '',
}
const sent = (clientMessageId?: string, content = 'reply'): Letter => ({
  id: 'sent',
  sender_id: 'self',
  content,
  image_count: 0,
  created_at: '',
  client_message_id: clientMessageId,
})
async function mountChat(initial: Letter[] = [original], recipient = peer) {
  vi.mocked(inbox.history).mockImplementation(async (_peer, after) => ({
    peer: recipient,
    ...state,
    items: after ? [] : initial,
  }))
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp(Conversation, { peer: recipient.id })
  app.mount(host)
  await vi.waitFor(() => expect(host.querySelector('.tiptap')).not.toBeNull())
  if (initial.length) await vi.waitFor(() => expect(inbox.mark).toHaveBeenCalled())
  await nextTick()
  const input = host.querySelector<HTMLElement & { editor: Editor }>('.tiptap')!
  const sendButton = () =>
    Array.from(host.querySelectorAll<HTMLButtonElement>('button')).find(
      (button) => button.textContent?.trim() === 'inbox.send',
    )!
  const enter = () => input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }))
  const close = () => {
    app.unmount()
    host.remove()
  }
  return { host, input, editor: input.editor, sendButton, enter, close }
}

async function quoteMessage(host: HTMLElement, index = 0) {
  const bubble = host.querySelectorAll<HTMLElement>('.message-row')[index]!
  bubble.dispatchEvent(
    new MouseEvent('contextmenu', {
      bubbles: true,
      cancelable: true,
      button: 2,
      clientX: 20,
      clientY: 20,
    }),
  )
  await vi.waitFor(() => expect(document.body.querySelector('[role="menuitem"]')).not.toBeNull())
  const item = document.body.querySelector<HTMLElement>('[role="menuitem"]')!
  expect(item.textContent?.trim()).toBe('inbox.reply')
  item.click()
  await vi.waitFor(() => expect(bubble.getAttribute('data-state')).toBe('closed'))
  await vi.waitFor(() => expect(document.body.querySelector('[role="menuitem"]')).toBeNull())
  await nextTick()
}

describe('Private message retries and references', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    vi.mocked(inbox.mark).mockResolvedValue(undefined)
  })

  it('blocks concurrent Enter and click; retries an unchanged text/image/quote payload with the exact same UUID', async () => {
    const chat = await mountChat()
    const { host, input, editor, sendButton, enter } = chat
    const revokeObjectURL = vi.fn()
    vi.stubGlobal(
      'URL',
      class extends URL {
        static createObjectURL = () => 'blob:reply-test-image'
        static revokeObjectURL = revokeObjectURL
      },
    )
    try {
      await quoteMessage(host)
      await nextTick()
      const draft = host.querySelector('[data-testid="reply-draft"]')!
      expect(draft.textContent).toContain('community.comment.replyingTo:Bird')
      expect(draft.textContent).toContain('<b>Original</b>')
      expect(draft.querySelector('[data-testid=letter-quote]')).toBeNull()
      expect(draft.querySelector('button')?.textContent?.trim()).toBe('action.cancel')
      expect(draft.classList.contains('text-muted-foreground')).toBe(true)
      expect(draft.classList.contains('min-h-5')).toBe(true)
      expect(host.querySelector('[data-testid="reply-draft"] b')).toBeNull()
      editor.commands.setContent('reply', true)
      const file = new File(['image'], 'a.png', { type: 'image/png' })
      const paste = new Event('paste', { bubbles: true, cancelable: true })
      Object.defineProperty(paste, 'clipboardData', { value: { files: [file] } })
      input.dispatchEvent(paste)
      await nextTick()
      let reject!: (error: Error) => void
      vi.mocked(inbox.send).mockImplementationOnce(
        () =>
          new Promise((_resolve, fail) => {
            reject = fail
          }),
      )
      enter()
      enter()
      sendButton().click()
      expect(inbox.send).toHaveBeenCalledTimes(1)
      const first = vi.mocked(inbox.send).mock.calls[0]!
      expect(first[3].clientMessageId).toMatch(
        /^[\da-f]{8}-[\da-f]{4}-4[\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/i,
      )
      expect(first[3].replyToId).toBe(original.id)
      expect(first[1]).toContain('attachment:0')
      expect(first[2]).toEqual([file])
      reject(new Error('network lost'))
      await vi.waitFor(() => expect(message.error).toHaveBeenCalledWith('network lost'))
      await vi.waitFor(() => expect(sendButton().disabled).toBe(false))
      expect(host.querySelector('[data-testid=reply-draft]')).not.toBeNull()
      expect(input.querySelector('img')?.getAttribute('src')).toBe('blob:reply-test-image')
      expect(revokeObjectURL).not.toHaveBeenCalled()
      vi.mocked(inbox.send).mockResolvedValue(sent(first[3].clientMessageId))
      enter()
      await vi.waitFor(() => expect(editor.isEmpty).toBe(true))
      expect(vi.mocked(inbox.send).mock.calls[1]).toEqual(first)
      expect(host.querySelector('[data-testid=reply-draft]')).toBeNull()
      expect(revokeObjectURL).toHaveBeenCalledWith('blob:reply-test-image')
    } finally {
      chat.close()
      vi.unstubAllGlobals()
    }
  })

  it('uses a fresh ID when the draft changes or a successful identical message is deliberately sent again', async () => {
    const chat = await mountChat()
    const { host, editor, sendButton, enter } = chat
    try {
      await quoteMessage(host)
      await nextTick()
      editor.commands.setContent('reply', true)
      vi.mocked(inbox.send).mockRejectedValueOnce(new Error('network'))
      enter()
      await vi.waitFor(() => expect(message.error).toHaveBeenCalledWith('network'))
      await vi.waitFor(() => expect(sendButton().disabled).toBe(false))
      const first = vi.mocked(inbox.send).mock.calls[0]![3]
      host.querySelector<HTMLButtonElement>('button[aria-label="inbox.cancelReply"]')!.click()
      expect(editor.getText()).toBe('reply')
      await nextTick()
      vi.mocked(inbox.send).mockResolvedValue(sent())
      enter()
      await vi.waitFor(() => expect(editor.isEmpty).toBe(true))
      const second = vi.mocked(inbox.send).mock.calls[1]![3]
      expect(second.replyToId).toBeUndefined()
      expect(second.clientMessageId).not.toBe(first.clientMessageId)
      editor.commands.setContent('reply', true)
      await vi.waitFor(() => expect(sendButton().disabled).toBe(false))
      enter()
      await vi.waitFor(() => expect(editor.isEmpty).toBe(true))
      expect(vi.mocked(inbox.send).mock.calls[2]![3].clientMessageId).not.toBe(
        second.clientMessageId,
      )
    } finally {
      chat.close()
    }
  })

  it('reconciles a lost response through polling without duplicate message bubbles or another send', async () => {
    const chat = await mountChat()
    const { host, editor, sendButton, enter } = chat
    try {
      editor.commands.setContent('reply', true)
      vi.mocked(inbox.send).mockRejectedValueOnce(new Error('network'))
      enter()
      await vi.waitFor(() => expect(message.error).toHaveBeenCalledWith('network'))
      await vi.waitFor(() => expect(sendButton().disabled).toBe(false))
      const id = vi.mocked(inbox.send).mock.calls[0]![3].clientMessageId
      // A peer UUID must not falsely confirm our draft.
      const other = { ...sent(id), id: 'other', sender_id: peer.id, content: 'other' }
      vi.mocked(inbox.history).mockResolvedValue({ peer, ...state, items: [other] })
      window.dispatchEvent(new Event('focus'))
      await vi.waitFor(() => expect(host.textContent).toContain('other'))
      expect(editor.getText()).toBe('reply')
      await vi.waitFor(() => expect(inbox.mark).toHaveBeenCalledWith('other'))
      await nextTick()
      const result = sent(id)
      vi.mocked(inbox.history).mockResolvedValue({
        peer,
        ...state,
        waiting_reply: true,
        items: [other, result, result],
      })
      window.dispatchEvent(new Event('focus'))
      await vi.waitFor(() => expect(editor.isEmpty).toBe(true))
      expect(host.querySelectorAll('.message-row')).toHaveLength(3)
      expect(inbox.send).toHaveBeenCalledTimes(1)
    } finally {
      chat.close()
    }
  })

  it('does not clear a newly edited draft when history later acknowledges a failed earlier send', async () => {
    const chat = await mountChat()
    const { host, editor, sendButton, enter } = chat
    try {
      editor.commands.setContent('reply', true)
      vi.mocked(inbox.send).mockRejectedValueOnce(new Error('network'))
      enter()
      await vi.waitFor(() => expect(message.error).toHaveBeenCalledWith('network'))
      await vi.waitFor(() => expect(sendButton().disabled).toBe(false))
      const id = vi.mocked(inbox.send).mock.calls[0]![3].clientMessageId
      editor.commands.setContent('next draft', true)
      await quoteMessage(host)
      vi.mocked(inbox.history).mockResolvedValue({ peer, ...state, items: [sent(id)] })
      window.dispatchEvent(new Event('focus'))
      await vi.waitFor(() => expect(host.querySelectorAll('.message-row')).toHaveLength(2))
      expect(editor.getText()).toBe('next draft')
      expect(host.querySelector('[data-testid=reply-draft]')).not.toBeNull()
      vi.mocked(inbox.send).mockResolvedValue(sent())
      enter()
      await vi.waitFor(() => expect(editor.isEmpty).toBe(true))
      const next = vi.mocked(inbox.send).mock.calls[1]!
      expect(next[1]).toBe('next draft')
      expect(next[3].replyToId).toBe(original.id)
      expect(next[3].clientMessageId).not.toBe(id)
    } finally {
      chat.close()
    }
  })

  it('renders safe quote previews for image-only, removed and legacy records', async () => {
    const quoted: Letter = {
      ...sent(),
      reply_to: {
        id: 'image',
        sender_id: peer.id,
        content: '![image](attachment:0)',
        image_count: 1,
      },
    }
    const removed: Letter = {
      ...sent(),
      id: 'removed',
      content: null,
      reply_to: original,
    }
    const chat = await mountChat([original, quoted, removed])
    try {
      const quotes = chat.host.querySelectorAll('[data-testid=letter-quote]')
      expect(quotes).toHaveLength(1)
      expect(quotes[0]?.textContent).toContain('inbox.imagePreview')
      expect(quotes[0]?.querySelector('img')).toBeNull()
      expect(chat.host.querySelectorAll('button[aria-label="inbox.reply"]')).toHaveLength(2)
      const actionRows = chat.host.querySelectorAll('.message-action-row')
      expect(
        actionRows[0]?.querySelector('svg.lucide-reply')?.classList.contains('-scale-x-100'),
      ).toBe(false)
      expect(
        actionRows[1]?.querySelector('svg.lucide-reply')?.classList.contains('-scale-x-100'),
      ).toBe(true)
      expect(actionRows[1]?.classList.contains('flex-row-reverse')).toBe(true)
      expect(actionRows[2]?.querySelector('button[aria-label="inbox.reply"]')).toBeNull()
      const rows = chat.host.querySelectorAll('.message-row')
      expect(rows[0]?.getAttribute('aria-haspopup')).toBe('menu')
      expect(rows[1]?.querySelector('[data-testid=letter-quote]')).not.toBeNull()
      expect(rows[1]?.getAttribute('aria-haspopup')).toBe('menu')
      expect(rows[2]?.getAttribute('aria-haspopup')).toBeNull()
      actionRows[1]?.querySelector<HTMLButtonElement>('button[aria-label="inbox.reply"]')?.click()
      await nextTick()
      expect(chat.host.querySelector('[data-testid=reply-draft]')?.textContent).toContain(
        'inbox.replySelf',
      )
      await quoteMessage(chat.host)
      expect(chat.host.querySelector('[data-testid=reply-draft]')?.textContent).toContain(
        '<b>Original</b>',
      )
      expect(chat.host.querySelector('[data-testid=reply-draft] b')).toBeNull()
    } finally {
      chat.close()
    }
  })

  it('reveals only the tapped message reply action on touch, without starting a reply until the arrow is tapped', async () => {
    const chat = await mountChat([original, sent(), { ...original, id: 'removed', content: null }])
    const { host, editor } = chat
    vi.stubGlobal(
      'matchMedia',
      vi.fn(() => ({ matches: false })),
    )
    try {
      const rows = host.querySelectorAll<HTMLElement>('.message-row')
      const actions = host.querySelectorAll<HTMLElement>('.message-action-row')
      const selected = () => host.querySelectorAll('[data-reply-selected="true"]')
      expect(selected()).toHaveLength(0)
      rows[0]!.click()
      await nextTick()
      expect(selected()).toHaveLength(1)
      expect(selected()[0]).toBe(actions[0])
      expect(host.querySelector('[data-testid="reply-draft"]')).toBeNull()
      rows[1]!.click()
      await nextTick()
      expect(selected()).toHaveLength(1)
      expect(selected()[0]).toBe(actions[1])
      rows[1]!.click()
      await nextTick()
      expect(selected()).toHaveLength(0)
      rows[0]!.click()
      await nextTick()
      host.querySelector('section')!.click()
      await nextTick()
      expect(selected()).toHaveLength(0)
      rows[2]!.click()
      await nextTick()
      expect(selected()).toHaveLength(0)
      editor.commands.setContent('existing draft')
      rows[1]!.click()
      await nextTick()
      actions[1]!.querySelector<HTMLButtonElement>('button[aria-label="inbox.reply"]')!.click()
      await nextTick()
      expect(selected()).toHaveLength(0)
      expect(host.querySelector('[data-testid="reply-draft"]')?.textContent).toContain(
        'inbox.replySelf',
      )
      expect(editor.getText()).toBe('existing draft')
      expect(inbox.send).not.toHaveBeenCalled()
    } finally {
      chat.close()
      vi.unstubAllGlobals()
    }
  })

  it('does not select messages on mouse clicks or while selecting text or activating a link', async () => {
    const chat = await mountChat([{ ...original, content: '[Link](https://example.com)' }, sent()])
    const { host } = chat
    const hover = vi.fn(() => ({ matches: true }))
    vi.stubGlobal('matchMedia', hover)
    try {
      const rows = host.querySelectorAll<HTMLElement>('.message-row')
      const selected = () => host.querySelectorAll('[data-reply-selected="true"]')
      rows[0]!.click()
      await nextTick()
      expect(selected()).toHaveLength(0)
      hover.mockReturnValue({ matches: false })
      const link = rows[0]!.querySelector('a')!
      link.addEventListener('click', (event) => event.preventDefault(), { once: true })
      link.click()
      await nextTick()
      expect(selected()).toHaveLength(0)
      const selection = window.getSelection()!
      selection.removeAllRanges()
      const range = document.createRange()
      range.selectNodeContents(rows[1]!.querySelector('.letter-body')!)
      selection.addRange(range)
      rows[1]!.click()
      await nextTick()
      expect(selected()).toHaveLength(0)
      selection.removeAllRanges()
      rows[1]!.click()
      await nextTick()
      expect(selected()).toHaveLength(1)
    } finally {
      window.getSelection()?.removeAllRanges()
      chat.close()
      vi.unstubAllGlobals()
    }
  })

  it('accepts a matching history acknowledgement even while the POST response is still pending', async () => {
    const chat = await mountChat()
    const { host, editor, enter } = chat
    try {
      editor.commands.setContent('reply', true)
      let reject!: (error: Error) => void
      vi.mocked(inbox.send).mockImplementationOnce(
        () =>
          new Promise((_resolve, fail) => {
            reject = fail
          }),
      )
      enter()
      const id = vi.mocked(inbox.send).mock.calls[0]![3].clientMessageId
      vi.mocked(inbox.history).mockResolvedValue({ peer, ...state, items: [sent(id)] })
      window.dispatchEvent(new Event('focus'))
      await vi.waitFor(() => expect(editor.isEmpty).toBe(true))
      expect(host.querySelectorAll('.message-row')).toHaveLength(2)
      reject(new Error('late network failure'))
      await nextTick()
      await nextTick()
      expect(message.error).not.toHaveBeenCalled()
      expect(inbox.send).toHaveBeenCalledTimes(1)
    } finally {
      chat.close()
    }
  })

  it('releases an acknowledged pending send and ignores its late error while a new send is in flight', async () => {
    const chat = await mountChat()
    const { editor, sendButton, enter } = chat
    try {
      editor.commands.setContent('first draft', true)
      let reject!: (error: Error) => void
      vi.mocked(inbox.send).mockImplementationOnce(
        () =>
          new Promise((_resolve, fail) => {
            reject = fail
          }),
      )
      enter()
      const id = vi.mocked(inbox.send).mock.calls[0]![3].clientMessageId
      vi.mocked(inbox.history).mockResolvedValue({
        peer,
        ...state,
        items: [sent(id, 'first draft')],
      })
      window.dispatchEvent(new Event('focus'))
      await vi.waitFor(() => expect(editor.isEmpty).toBe(true))
      editor.commands.setContent('second draft', true)
      await vi.waitFor(() => expect(sendButton().disabled).toBe(false))
      let finish!: (letter: Letter) => void
      vi.mocked(inbox.send).mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            finish = resolve
          }),
      )
      enter()
      await vi.waitFor(() => expect(sendButton().disabled).toBe(true))
      reject(new Error('late first request'))
      await nextTick()
      await nextTick()
      expect(editor.getText()).toBe('second draft')
      expect(sendButton().disabled).toBe(true)
      expect(message.error).not.toHaveBeenCalled()
      expect(vi.mocked(inbox.send).mock.calls[1]![3].clientMessageId).not.toBe(id)
      finish({ ...sent(), id: 'second', content: 'second draft' })
      await vi.waitFor(() => expect(editor.isEmpty).toBe(true))
    } finally {
      chat.close()
    }
  })

  it('never clears the new peer draft when an earlier conversation send finally resolves', async () => {
    const first = await mountChat()
    first.editor.commands.setContent('reply', true)
    let finish!: (letter: Letter) => void
    vi.mocked(inbox.send).mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finish = resolve
        }),
    )
    first.enter()
    first.close()
    const recipient = { ...peer, id: 'peer-two', nickname: 'Second peer' }
    const second = await mountChat([], recipient)
    try {
      second.editor.commands.setContent('next peer draft', true)
      finish(sent())
      await nextTick()
      await nextTick()
      expect(second.editor.getText()).toBe('next peer draft')
      expect(second.host.querySelector('[data-testid=reply-draft]')).toBeNull()
      expect(inbox.send).toHaveBeenCalledTimes(1)
    } finally {
      second.close()
    }
  })

  it('suppresses stale send failure feedback after the conversation has been destroyed', async () => {
    const chat = await mountChat()
    chat.editor.commands.setContent('reply', true)
    let reject!: (error: Error) => void
    vi.mocked(inbox.send).mockImplementationOnce(
      () =>
        new Promise((_resolve, fail) => {
          reject = fail
        }),
    )
    chat.enter()
    expect(inbox.send).toHaveBeenCalledTimes(1)
    chat.close()
    reject(new Error('late response'))
    await nextTick()
    expect(message.error).not.toHaveBeenCalled()
  })
})
