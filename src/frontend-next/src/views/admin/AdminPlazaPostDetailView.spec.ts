import { createApp, h, nextTick } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  adminGetPlazaPost,
  adminSetPlazaPostStatus,
  deletePlazaPost,
  getPlazaPost,
} from '@/api/community'
import { TooltipProvider } from '@/components/ui/tooltip'
import { confirmDialog } from '@/utils/feedback'
import PublicPlazaPostDetailView from '@/views/community/PlazaPostDetailView.vue'
import AdminPlazaPostDetailView from './AdminPlazaPostDetailView.vue'

const { viewer, push } = vi.hoisted(() => ({
  push: vi.fn(),
  viewer: { isLoggedIn: true, isAdmin: false, user: { id: 'other' } },
}))

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { id: 'post-a' }, path: '/plaza/post-a', meta: {} }),
  useRouter: () => ({ push }),
}))
vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/stores/user', () => ({
  useUserStore: () => viewer,
}))
vi.mock('@/api/community', () => ({
  adminGetPlazaPost: vi.fn(),
  adminSetPlazaPostStatus: vi.fn(),
  getPlazaPost: vi.fn(),
  deletePlazaPost: vi.fn(),
}))
vi.mock('@/utils/feedback', () => ({
  confirmDialog: vi.fn(),
  message: { error: vi.fn(), success: vi.fn() },
}))
vi.mock('@/components/common/UserProfileLink.vue', () => ({
  default: { props: ['nickname'], template: '<a><slot>{{ nickname }}</slot></a>' },
}))
vi.mock('@/components/common/BaseAvatar.vue', () => ({
  default: { props: ['size'], template: '<span :data-avatar-size="size" />' },
}))
vi.mock('@/components/common/MarkdownView.vue', () => ({
  default: { props: ['source'], template: '<div :data-markdown="source" />' },
}))
vi.mock('@/components/community/ReportDialog.vue', () => ({
  default: { props: ['open'], template: '<div :data-report-open="String(open)" />' },
}))
vi.mock('@/components/community/CommentThread.vue', () => ({
  default: { template: '<div />' },
}))
vi.mock('@/components/community/CommentThreadAsync', () => ({
  default: {
    props: ['targetType', 'targetId', 'disabled', 'adminMode', 'flat'],
    template: '<div :data-target-id="targetId" :data-target-type="targetType" :data-disabled="disabled" :data-admin-mode="adminMode" :data-flat="flat" />',
  },
}))

const post = {
  id: 'post-a',
  title: 'Sample post',
  description: '# Shared body',
  author: { id: 'author-a', nickname: 'Author' },
  status: 'published' as const,
  created_at: '2026-12-01T10:00:00Z',
  updated_at: '2026-12-02T10:00:00Z',
}

const cleanup: Array<() => void> = []

async function mount(view: typeof AdminPlazaPostDetailView | typeof PublicPlazaPostDetailView) {
  const el = document.createElement('div')
  document.body.append(el)
  const app = createApp({ render: () => h(TooltipProvider, null, { default: () => h(view) }) })
  app.mount(el)
  cleanup.push(() => {
    app.unmount()
    el.remove()
  })
  await nextTick()
  await nextTick()
  return el
}

beforeEach(() => {
  vi.clearAllMocks()
  viewer.isAdmin = false
  viewer.user.id = 'other'
  vi.mocked(adminGetPlazaPost).mockResolvedValue({ ...post, excerpt: '' })
  vi.mocked(getPlazaPost).mockResolvedValue({ ...post, description_excerpt: '' })
  vi.mocked(adminSetPlazaPostStatus).mockResolvedValue(undefined)
  vi.mocked(confirmDialog).mockResolvedValue(true)
})

afterEach(() => {
  cleanup.splice(0).forEach((fn) => fn())
})

describe('plaza post detail routes', () => {
  it('renders the same post header and body and keeps each route’s actions', async () => {
    const admin = await mount(AdminPlazaPostDetailView)
    const publicPage = await mount(PublicPlazaPostDetailView)
    expect(adminGetPlazaPost).toHaveBeenCalledWith('post-a')
    expect(getPlazaPost).toHaveBeenCalledWith('post-a')
    for (const view of [admin, publicPage]) {
      expect(view.querySelectorAll('h1')).toHaveLength(1)
      expect(view.querySelector('h1')?.textContent).toBe(post.title)
      expect(view.querySelector('[data-avatar-size]')?.getAttribute('data-avatar-size')).toBe('40')
      expect(view.querySelector('[data-markdown]')?.getAttribute('data-markdown')).toBe(post.description)
      const thread = view.querySelector('[data-target-id]')
      expect(thread?.getAttribute('data-target-id')).toBe(post.id)
      expect(thread?.getAttribute('data-target-type')).toBe('plaza_post')
      expect(thread?.hasAttribute('data-flat')).toBe(true)
    }
    expect(admin.querySelector('[data-target-id]')?.getAttribute('data-admin-mode')).toBe('true')
    expect(publicPage.querySelector('[data-target-id]')?.getAttribute('data-admin-mode')).toBe('false')
    const actionText = (view: HTMLElement) => Array.from(view.querySelectorAll('button'), (b) => b.textContent?.trim())
    expect(actionText(admin)).toEqual(['admin.solutions.remove'])
    expect(actionText(publicPage)).toEqual([''])
    const report = publicPage.querySelector<HTMLButtonElement>('button[aria-label="community.report.short"]')
    expect(report?.parentElement?.previousElementSibling?.tagName).toBe('TIME')
    expect(report?.querySelector('svg')?.getAttribute('aria-hidden')).toBe('true')
    report?.click()
    await nextTick()
    expect(publicPage.querySelector('[data-report-open="true"]')).toBeTruthy()
  })

  it('uses an icon for remove on the public route without bypassing confirmation', async () => {
    viewer.isAdmin = true
    vi.mocked(confirmDialog).mockResolvedValue(false)
    const publicPage = await mount(PublicPlazaPostDetailView)
    const remove = publicPage.querySelector<HTMLButtonElement>('button[aria-label="plaza.deleteTitle"]')
    expect(remove?.parentElement?.previousElementSibling?.tagName).toBe('TIME')
    expect(remove?.textContent?.trim()).toBe('')
    expect(remove?.querySelector('svg')?.getAttribute('aria-hidden')).toBe('true')
    remove?.click()
    await nextTick()
    expect(confirmDialog).toHaveBeenCalledWith(expect.objectContaining({ danger: true }))
    expect(deletePlazaPost).not.toHaveBeenCalled()
  })

  it('puts the owner edit icon after the remove icon beside the date', async () => {
    viewer.user.id = post.author.id
    const publicPage = await mount(PublicPlazaPostDetailView)
    const edit = publicPage.querySelector<HTMLButtonElement>('header button[aria-label="plaza.edit"]')
    expect(edit?.textContent?.trim()).toBe('')
    expect(edit?.querySelector('svg')).toBeTruthy()
    expect(edit?.previousElementSibling?.getAttribute('aria-label')).toBe('plaza.deleteTitle')
    expect(edit?.parentElement?.previousElementSibling?.tagName).toBe('TIME')
    edit?.click()
    expect(push).toHaveBeenCalledWith('/plaza/post-a/edit')
  })

  it('still confirms removal and permits restoration on the admin route', async () => {
    const admin = await mount(AdminPlazaPostDetailView)
    vi.mocked(adminGetPlazaPost).mockResolvedValue({ ...post, excerpt: '', status: 'removed' })
    admin.querySelector('button')?.click()
    await vi.waitFor(() => {
      expect(confirmDialog).toHaveBeenCalledWith(expect.objectContaining({ danger: true }))
      expect(adminSetPlazaPostStatus).toHaveBeenCalledWith('post-a', 'removed')
      expect(admin.querySelector('button')?.textContent).toContain('admin.solutions.restore')
    })
    expect(admin.textContent).toContain('plaza.statusRemoved')
    expect(admin.querySelector('[data-target-id]')?.getAttribute('data-admin-mode')).toBe('true')
    vi.mocked(adminGetPlazaPost).mockResolvedValue({ ...post, excerpt: '' })
    admin.querySelector('button')?.click()
    await vi.waitFor(() => {
      expect(adminSetPlazaPostStatus).toHaveBeenCalledWith('post-a', 'published')
      expect(admin.querySelector('button')?.textContent).toContain('admin.solutions.remove')
    })
  })
})
