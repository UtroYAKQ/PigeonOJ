import { createApp, nextTick } from 'vue'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('vue-i18n', () => ({
  useI18n: () => ({
    t: (key: string, params?: Record<string, string>) =>
      params?.name ? `${key}:${params.name}` : key,
  }),
}))
const route = vi.hoisted(() => ({ query: {} as { comment?: string } }))
vi.mock('vue-router', () => ({ useRoute: () => route }))
vi.mock('@lucide/vue', () => ({
  Loader2: { template: '<span />' },
  MessageSquare: { template: '<span />' },
  MessageSquarePlus: { template: '<span />' },
  X: { template: '<span />' },
}))
vi.mock('@/stores/user', () => ({
  useUserStore: () => ({ isLoggedIn: true, user: { id: 'me', nickname: '我', avatar_url: null } }),
}))
vi.mock('@/api/community', () => ({
  listComments: vi.fn(),
  createComment: vi.fn(),
  deleteComment: vi.fn(),
  adminSetCommentStatus: vi.fn(),
}))
vi.mock('@/components/common/UserProfileLink.vue', () => ({
  default: { template: '<span><slot /></span>' },
}))
vi.mock('@/components/common/BaseAvatar.vue', () => ({ default: { template: '<span />' } }))
vi.mock('@/components/common/LineList.vue', () => ({
  default: {
    props: ['items'],
    template:
      '<div><div v-for="item in items" :key="item.id"><slot name="item" :item="item" /></div><slot /></div>',
  },
}))
vi.mock('@/components/community/ReportDialog.vue', () => ({ default: { template: '<span />' } }))
vi.mock('./RichComposer.vue', () => ({
  default: {
    props: ['placeholder'],
    emits: ['send'],
    methods: { clear() {}, focus() {} },
    template:
      '<button type="button" class="composer-send" @click="$emit(\'send\', \'回复内容\', [])">{{ placeholder }}</button>',
  },
}))
vi.mock('@/utils/feedback', () => ({
  message: { error: vi.fn(), success: vi.fn() },
  confirmDialog: vi.fn(),
}))
vi.mock('@/utils/format', () => ({ formatDateTime: () => 'time' }))
vi.mock('@/utils/markdown', () => ({ renderCommentMarkdown: (value: string) => value }))

import { createComment, listComments } from '@/api/community'
import CommentThread from './CommentThread.vue'

const author = { id: 'author', nickname: '楼主', avatar_url: null }
const replier = { id: 'replier', nickname: '路人甲', avatar_url: null }
const me = { id: 'me', nickname: '我', avatar_url: null }

function comment(overrides: Record<string, unknown> = {}) {
  return {
    id: 'top',
    parent_id: null,
    reply_to: null,
    content: '一级评论',
    author,
    is_deleted: false,
    created_at: '',
    reply_count: 0,
    replies: [],
    ...overrides,
  }
}

function page() {
  const first = comment({ id: 'r1', parent_id: 'top', content: '同感', author: replier })
  const nested = comment({
    id: 'r2',
    parent_id: 'top',
    content: '回复你',
    author: me,
    reply_to: { id: 'r1', author: replier, is_deleted: false },
  })
  const deletedTarget = comment({
    id: 'r3',
    parent_id: 'top',
    content: '回复已删除',
    author: replier,
    reply_to: { id: 'gone', author: null, is_deleted: true },
  })
  return {
    items: [comment({ reply_count: 3, replies: [first, nested, deletedTarget] })],
    total: 1,
    page: 1,
    page_size: 10,
  }
}

async function mount(options: { disabled?: boolean; readonly?: boolean } = {}) {
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp(CommentThread, { targetType: 'solution', targetId: 'sid', flat: true, ...options })
  app.mount(host)
  await vi.waitFor(() => expect(host.textContent).toContain('一级评论'))
  return { host, app }
}

function replyButton(host: HTMLElement, id: string) {
  return Array.from(host.querySelectorAll<HTMLButtonElement>(`#comment-${id} button`)).find(
    (button) => button.textContent?.trim() === 'community.comment.reply',
  )!
}

describe('CommentThread', () => {
  beforeEach(() => {
    route.query = {}
    vi.mocked(listComments).mockReset()
    vi.mocked(createComment).mockReset()
    vi.mocked(listComments).mockResolvedValue(page() as never)
    vi.mocked(createComment).mockResolvedValue(comment() as never)
  })

  it('loads comments but hides every mutation in a read-only team context', async () => {
    const { host, app } = await mount({ readonly: true })
    try {
      expect(listComments).toHaveBeenCalledWith(expect.objectContaining({ target_type: 'solution', target_id: 'sid' }))
      expect(host.textContent).toContain('一级评论')
      expect(host.textContent).not.toContain('community.comment.write')
      expect(Array.from(host.querySelectorAll('button')).some((button) => button.textContent?.trim() === 'community.comment.reply')).toBe(false)
      expect(host.textContent).not.toContain('community.report.short')
      expect(host.textContent).not.toContain('action.delete')
      expect(host.querySelector('.composer-send')).toBeNull()
    } finally {
      app.unmount()
      host.remove()
    }
  })

  it('keeps existing comments visible when new commenting is disabled', async () => {
    const { host, app } = await mount({ disabled: true })
    try {
      expect(host.textContent).toContain('一级评论')
      expect(host.textContent).not.toContain('community.comment.write')
      expect(Array.from(host.querySelectorAll('button')).some((button) => button.textContent?.trim() === 'community.comment.reply')).toBe(false)
      expect(host.querySelector('.composer-send')).toBeNull()
    } finally {
      app.unmount()
      host.remove()
    }
  })

  it.each([false, true])('scrolls to and briefly highlights the focused reply (reduced motion: %s)', async (reduce) => {
    vi.useFakeTimers()
    const id = '82cec972-4cd7-4b20-b503-d6144b9d9968'
    route.query = { comment: id }
    vi.mocked(listComments).mockResolvedValueOnce({
      ...page(),
      items: [comment({
        replies: [comment({ id, parent_id: 'top', content: '来自信箱的回复' })],
        reply_count: 1,
      })],
    } as never)
    vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: reduce })))
    const scroll = vi.fn()
    Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', { value: scroll, configurable: true })
    const { host, app } = await mount()
    try {
      await vi.waitFor(() => expect(scroll).toHaveBeenCalledWith({
        behavior: reduce ? 'instant' : 'smooth',
        block: 'center',
      }))
      const reply = host.querySelector('#comment-' + id)
      expect(reply?.classList.contains('comment-focused')).toBe(true)
      await vi.advanceTimersByTimeAsync(1600)
      expect(reply?.classList.contains('comment-focused')).toBe(false)
      expect(host.querySelector('#comment-' + id)).toBe(reply)
      expect(scroll).toHaveBeenCalledTimes(1)
      expect(listComments).toHaveBeenCalledTimes(1)
      expect(listComments).toHaveBeenCalledWith(expect.objectContaining({
        focus_comment_id: id,
        page: 1,
      }))
    } finally {
      app.unmount()
      host.remove()
      Reflect.deleteProperty(HTMLElement.prototype, 'scrollIntoView')
      vi.unstubAllGlobals()
      vi.useRealTimers()
    }
  })

  it('replies to a reply under the same top-level comment and shows the target name', async () => {
    const { host, app } = await mount()
    try {
      expect(host.textContent).toContain('community.comment.replyingTo:路人甲')
      expect(host.textContent).toContain(
        'community.comment.replyingTo:community.comment.deletedReplyTarget',
      )
      replyButton(host, 'r1').click()
      await nextTick()
      const send = host.querySelector<HTMLButtonElement>('.composer-send')!
      expect(send.textContent).toContain('community.comment.replyPlaceholder:路人甲')
      send.click()
      await vi.waitFor(() =>
        expect(createComment).toHaveBeenCalledWith({
          target_type: 'solution',
          target_id: 'sid',
          parent_id: 'top',
          reply_to_id: 'r1',
          content: '回复内容',
        }),
      )
    } finally {
      app.unmount()
      host.remove()
    }
  })

  it('keeps the write button label unchanged when toggling the composer', async () => {
    const { host, app } = await mount()
    try {
      const write = Array.from(host.querySelectorAll<HTMLButtonElement>('header button')).find(
        (button) => button.textContent?.includes('community.comment.write'),
      )!
      write.click()
      await nextTick()
      expect(write.textContent).toContain('community.comment.write')
      expect(write.textContent).not.toContain('community.comment.collapse')
    } finally {
      app.unmount()
      host.remove()
    }
  })

  it('keeps direct top-level replies without reply_to_id', async () => {
    const { host, app } = await mount()
    try {
      replyButton(host, 'top').click()
      await nextTick()
      const send = host.querySelector<HTMLButtonElement>('.composer-send')!
      expect(send.textContent).toContain('community.comment.replyPlaceholder:楼主')
      send.click()
      await vi.waitFor(() =>
        expect(createComment).toHaveBeenCalledWith({
          target_type: 'solution',
          target_id: 'sid',
          parent_id: 'top',
          content: '回复内容',
        }),
      )
    } finally {
      app.unmount()
      host.remove()
    }
  })
})
