import { createApp, h, nextTick } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { i18n } from '@/i18n'
import { TooltipProvider } from '@/components/ui/tooltip'
import type { ResourcePage } from '@/api/resources'

vi.mock('@/api/resources', () => ({
  adminListResources: vi.fn(),
  adminPreviewResource: vi.fn(),
}))
vi.mock('@/utils/feedback', () => ({
  message: { error: vi.fn(), success: vi.fn(), warning: vi.fn(), info: vi.fn() },
}))
import { adminListResources, adminPreviewResource } from '@/api/resources'
import AdminResourcesView from './AdminResourcesView.vue'

const snapshot: ResourcePage = {
  scanned_at: '2026-12-25T16:00:00Z',
  scan_complete: true,
  summary: { count: 3, bytes: 400, referenced_count: 2, unreferenced_count: 1 },
  items: [
    {
      object_key: 'blobs/public/' + 'a'.repeat(64),
      kind: 'public',
      status: 'unreferenced',
      size: 100,
      last_modified: '2026-10-25T16:00:00Z',
    },
    {
      object_key: 'blobs/private/' + 'c'.repeat(64),
      kind: 'private',
      status: 'referenced',
      size: 100,
      last_modified: '2026-12-25T16:00:00Z',
    },
    {
      object_key: 'blobs/inbox/' + 'b'.repeat(64),
      kind: 'inbox',
      status: 'referenced',
      size: 200,
      last_modified: '2026-12-25T16:00:00Z',
    },
  ],
  total: 3,
  page: 1,
  page_size: 20,
}

async function mount() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:pathMatch(.*)*', component: { render: () => null } }],
  })
  await router.push('/admin/resources')
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({
    render: () => h(TooltipProvider, null, { default: () => h(AdminResourcesView) }),
  })
    .use(router)
    .use(i18n)
  app.mount(host)
  await vi.waitFor(() => expect(host.textContent).toContain('aaaaaaaa'))
  const buttons = (label: string) =>
    Array.from(host.querySelectorAll<HTMLButtonElement>('button')).filter(
      (b) => b.textContent?.trim() === label,
    )
  return {
    host,
    buttons,
    close: () => {
      app.unmount()
      host.remove()
    },
  }
}

describe('read-only resource management', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    i18n.global.locale.value = 'zh-CN'
    vi.mocked(adminListResources).mockResolvedValue(snapshot)
    vi.mocked(adminPreviewResource).mockResolvedValue({
      content: '<b>1 2</b>',
      truncated: true,
      problem_title: 'Test',
    })
  })

  it('has no cleanup action and only requests a bounded judge resource preview on click', async () => {
    const view = await mount()
    try {
      expect(view.host.textContent).not.toContain('清理')
      expect(adminPreviewResource).not.toHaveBeenCalled()
      view.buttons('预览')[1]!.click()
      await vi.waitFor(() =>
        expect(document.body.querySelector('[role="dialog"] pre')?.textContent).toBe('<b>1 2</b>'),
      )
      expect(document.body.querySelector('[role="dialog"] b')).toBeNull()
      expect(adminPreviewResource).toHaveBeenCalledExactlyOnceWith(snapshot.items[1]!.object_key)
      expect(document.body.textContent).toContain('仅展示前 64 KB')
    } finally {
      view.close()
    }
  })

  it('does not request or display private-message payloads', async () => {
    const view = await mount()
    try {
      view.buttons('资源详情')[0]!.click()
      await nextTick()
      await vi.waitFor(() => expect(document.body.textContent).toContain('blobs/inbox/'))
      expect(document.body.querySelector('[role="dialog"] img')).toBeNull()
      expect(document.body.querySelector('[role="dialog"] pre')).toBeNull()
      expect(adminPreviewResource).not.toHaveBeenCalled()
    } finally {
      view.close()
    }
  })

  it('shows an unavailable reference scan without claiming no references', async () => {
    vi.mocked(adminListResources).mockResolvedValue({ ...snapshot, scan_complete: false })
    const view = await mount()
    try {
      expect(view.host.textContent).toContain('引用扫描未完成')
      expect(view.host.textContent).not.toContain('清理')
    } finally {
      view.close()
    }
  })
})
