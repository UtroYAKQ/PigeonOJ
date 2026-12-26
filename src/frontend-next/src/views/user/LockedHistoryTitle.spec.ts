import { createApp, nextTick } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { beforeEach, expect, it, vi } from 'vitest'

import { listBookmarks, removeBookmark } from '@/api/problems'
import { getMySubmissions } from '@/api/users'
import { i18n } from '@/i18n'
import { confirmDialog } from '@/utils/feedback'
import type { BookmarkItem, UserRecentSubmission } from '@/types'
import WrongBookView from './WrongBookView.vue'
import UserSubmissionsView from './UserSubmissionsView.vue'

vi.mock('@/api/problems', () => ({
  listBookmarks: vi.fn(),
  removeBookmark: vi.fn(),
}))
vi.mock('@/api/users', () => ({ getMySubmissions: vi.fn() }))
vi.mock('@/utils/feedback', () => ({ confirmDialog: vi.fn(), message: { error: vi.fn() } }))

const translate = (key: string) => (i18n.global as unknown as { t: (key: string) => string }).t(key)
const snapshot = '录入时保存的历史题名'
const legacy = translate('wrongBook.locked')
const sentinel = 'live-private-tag'
const bookmarkRows: BookmarkItem[] = [
  { id: 'p1', title: snapshot, locked: true },
  { id: 'p2', title: null, locked: true },
  { id: 'p3', title: '可访问题目', locked: false, status: 'published', time_limit_ms: 1000,
    memory_limit_mb: 256, tags: [{ id: 't3', name: '公开标签' }] },
]
const ownSubmission = (id: string, problem_title: string | null, locked: boolean): UserRecentSubmission => ({
  id, problem_id: 'p-' + id, problem_title, locked,
  context_type: 'personal', submit_type: 'practice', contest_phase: null,
  status: 'accepted', language: 'cpp17', created_at: '2026-12-24T00:00:00Z',
})

async function mount(path: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/user/wrong-book', component: WrongBookView },
      { path: '/user/submissions', component: UserSubmissionsView },
      { path: '/user/wrong-book/:id', component: {} },
      { path: '/user/problems/:id', component: {} },
      { path: '/user/submissions/:id', component: {} },
    ],
  })
  await router.push(path)
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp(path.includes('wrong-book') ? WrongBookView : UserSubmissionsView)
    .use(router).use(i18n).provide('refreshStats', vi.fn(async () => {}))
  app.mount(host)
  return { router, host, cleanup: () => { app.unmount(); host.remove() } }
}

beforeEach(() => vi.clearAllMocks())

it('shows locked historical titles, opens confirmation on row/title/keyboard and removes only after approval', async () => {
  // 响应中若意外存在多余元数据，锁定行也不将它渲染为当前题目属性。
  const rows = [
    { ...bookmarkRows[0], tags: [{ id: 'private', name: sentinel }], difficulty: 9999 },
    ...bookmarkRows.slice(1),
  ] as BookmarkItem[]
  vi.mocked(listBookmarks).mockResolvedValue({ items: rows, total: 3, page: 1, page_size: 20 })
  vi.mocked(removeBookmark).mockResolvedValue({ bookmarked: false })
  const { host, router, cleanup } = await mount('/user/wrong-book')
  try {
    await vi.waitFor(() => expect(host.querySelectorAll('tbody tr')).toHaveLength(3))
    const [locked, old, accessible] = [...host.querySelectorAll<HTMLTableRowElement>('tbody tr')]
    expect(locked!.textContent).toContain(snapshot)
    expect(old!.textContent).toContain(legacy)
    expect(locked!.querySelector('[aria-label="' + legacy + '"]')).not.toBeNull()
    for (const row of [locked!, old!]) {
      const title = row.querySelector('td span[data-state]')
      expect(title?.classList.contains('font-medium')).toBe(true)
      expect(title?.classList.contains('text-foreground')).toBe(true)
      expect(title?.classList.contains('text-muted-foreground')).toBe(false)
    }
    expect(locked!.textContent).not.toContain(sentinel)
    expect(locked!.textContent).not.toContain('9999')
    expect(locked!.getAttribute('role')).toBe('button')
    expect(old!.getAttribute('tabindex')).toBe('0')
    expect(locked!.querySelector('td button')).toBeNull()
    expect(locked!.querySelector('td a')).toBeNull()
    expect(locked!.querySelectorAll('td')).toHaveLength(5)

    let cancel!: (value: boolean) => void
    vi.mocked(confirmDialog).mockImplementationOnce(() => new Promise(resolve => { cancel = resolve }))
    locked!.querySelector<HTMLElement>('td span[data-state]')!.click()
    locked!.click()
    locked!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    expect(confirmDialog).toHaveBeenCalledTimes(1)
    expect(confirmDialog).toHaveBeenCalledWith({
      title: legacy, content: translate('wrongBook.lockedHint'),
      positiveText: translate('wrongBook.remove'), negativeText: translate('action.cancel'), danger: true,
    })
    expect(removeBookmark).not.toHaveBeenCalled()
    cancel(false)
    await nextTick()
    expect(removeBookmark).not.toHaveBeenCalled()
    expect(router.currentRoute.value.path).toBe('/user/wrong-book')

    // Legacy locked rows support keyboard activation as well.
    vi.mocked(confirmDialog).mockResolvedValueOnce(false)
    old!.dispatchEvent(new KeyboardEvent('keydown', { key: ' ', bubbles: true }))
    expect(confirmDialog).toHaveBeenCalledTimes(2)
    await nextTick()
    expect(removeBookmark).not.toHaveBeenCalled()

    // Confirm once, and ignore repeated activation while the removal request is pending.
    vi.mocked(confirmDialog).mockResolvedValueOnce(true)
    let removed!: (value: { bookmarked: boolean }) => void
    vi.mocked(removeBookmark).mockImplementationOnce(() => new Promise(resolve => { removed = resolve }))
    locked!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    await vi.waitFor(() => expect(removeBookmark).toHaveBeenCalledWith('p1'))
    locked!.click()
    expect(confirmDialog).toHaveBeenCalledTimes(3)
    expect(removeBookmark).toHaveBeenCalledTimes(1)
    vi.mocked(listBookmarks).mockResolvedValue({ items: rows.slice(1), total: 2, page: 1, page_size: 20 })
    removed({ bookmarked: false })
    await vi.waitFor(() => expect(host.querySelectorAll('tbody tr')).toHaveLength(2))
    expect(router.currentRoute.value.path).toBe('/user/wrong-book')
    expect(host.textContent).not.toContain(snapshot)
    const titleLink = accessible!.querySelector<HTMLAnchorElement>('td a')!
    expect(titleLink.getAttribute('href')).toBe('/user/wrong-book/p3')
    expect(titleLink.target).toBe('_blank')
    expect(titleLink.rel).toBe('noopener')
    const opened = vi.fn((event: MouseEvent) => event.preventDefault())
    titleLink.addEventListener('click', opened)
    accessible!.click()
    expect(opened).toHaveBeenCalledOnce()
    expect(router.currentRoute.value.path).toBe('/user/wrong-book')
  } finally {
    cleanup()
  }
})

it('shows historic submission names and keeps only the own-result row navigation', async () => {
  vi.mocked(getMySubmissions).mockResolvedValue({
    items: [ownSubmission('s1', snapshot, true), ownSubmission('s2', null, true), ownSubmission('s3', '可访问题目', false)],
    total: 3, page: 1, page_size: 20,
  })
  const { host, router, cleanup } = await mount('/user/submissions')
  try {
    await vi.waitFor(() => expect(host.querySelectorAll('tbody tr')).toHaveLength(3))
    const [locked, old, accessible] = [...host.querySelectorAll<HTMLTableRowElement>('tbody tr')]
    expect(locked!.textContent).toContain(snapshot)
    expect(old!.textContent).toContain(legacy)
    expect(locked!.querySelector('[aria-label="' + legacy + '"]')).not.toBeNull()
    for (const row of [locked!, old!]) {
      const title = row.querySelector('td span[data-state]')
      expect(title?.classList.contains('font-medium')).toBe(true)
      expect(title?.classList.contains('text-foreground')).toBe(true)
      expect(title?.classList.contains('text-muted-foreground')).toBe(false)
    }
    expect(locked!.querySelector('td button')).toBeNull()
    expect(locked!.querySelector('td a')).toBeNull()
    // Locked title itself is not a title link or keyboard button.
    locked!.querySelector<HTMLElement>('td span[data-state]')!.click()
    await nextTick()
    expect(router.currentRoute.value.path).toBe('/user/submissions')
    locked!.click()
    await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/user/submissions/s1'))

    await router.push('/user/submissions')
    await nextTick()
    const problemTitle = accessible!.querySelector<HTMLAnchorElement>('td a')!
    expect(problemTitle.classList.contains('hover:underline')).toBe(false)
    expect(problemTitle.getAttribute('href')).toBe('/user/problems/p-s3')
    expect(problemTitle.target).toBe('_blank')
    expect(problemTitle.rel).toBe('noopener')
    const opened = vi.fn((event: MouseEvent) => event.preventDefault())
    problemTitle.addEventListener('click', opened)
    problemTitle.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }))
    expect(opened).toHaveBeenCalledOnce()
    expect(router.currentRoute.value.path).toBe('/user/submissions')
    accessible!.click()
    await vi.waitFor(() => expect(router.currentRoute.value.path).toBe('/user/submissions/s3'))
  } finally {
    cleanup()
  }
})
