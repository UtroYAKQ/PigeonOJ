import { createApp, h, nextTick } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/api/http'
import { i18n } from '@/i18n'
import { TooltipProvider } from '@/components/ui/tooltip'
import type { ResourceItem, ResourcePage } from '@/api/resources'

vi.mock('@/api/resources', () => ({
  adminCleanupResource: vi.fn(),
  adminListResources: vi.fn(),
  adminPreviewResource: vi.fn(),
}))
vi.mock('@/utils/feedback', () => ({
  message: { error: vi.fn(), success: vi.fn(), warning: vi.fn(), info: vi.fn() },
}))
import { adminCleanupResource, adminListResources, adminPreviewResource } from '@/api/resources'
import AdminResourcesView from './AdminResourcesView.vue'

const snapshot: ResourcePage = {
  scanned_at: '2026-12-25T16:00:00Z',
  scan_complete: true,
  metadata_complete: true,
  references_complete: true,
  summary: { count: 4, bytes: 450, referenced_count: 2, unreferenced_count: 2 },
  items: [
    {
      object_key: 'blobs/public/' + 'a'.repeat(64),
      kind: 'public',
      status: 'unreferenced',
      cleanup_pending: false,
      can_retry_cleanup: false,
      can_cleanup: false,
      reference_count: 0,
      reference_sources: [],
      size: 100,
      last_modified: '2026-10-25T16:00:00Z',
    },
    {
      object_key: 'blobs/private/' + 'c'.repeat(64),
      kind: 'private',
      status: 'referenced',
      cleanup_pending: false,
      can_retry_cleanup: false,
      can_cleanup: false,
      reference_count: 2,
      reference_sources: [{ source_type: 'test_cases', count: 2 }],
      size: 100,
      last_modified: '2026-12-25T16:00:00Z',
    },
    {
      object_key: 'blobs/inbox/' + 'b'.repeat(64),
      kind: 'inbox',
      status: 'referenced',
      cleanup_pending: false,
      can_retry_cleanup: false,
      can_cleanup: false,
      reference_count: 1,
      reference_sources: [{ source_type: 'messages', count: 1 }],
      size: 200,
      last_modified: '2026-12-25T16:00:00Z',
    },
    {
      object_key: 'blobs/inbox/' + 'd'.repeat(64),
      kind: 'inbox',
      status: 'unreferenced',
      cleanup_pending: false,
      can_retry_cleanup: false,
      can_cleanup: true,
      reference_count: 0,
      reference_sources: [],
      size: 50,
      last_modified: '2026-10-25T16:00:00Z',
    },
  ],
  total: 4,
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

const inDialog = (label: string, role = 'dialog') => {
  const button = [...document.querySelectorAll<HTMLButtonElement>(`[role="${role}"] button`)].find(
    (b) => b.textContent?.trim() === label,
  )
  expect(button).toBeDefined()
  return button!
}

describe('resource directory', () => {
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

  it('only requests a bounded judge resource preview on click and cannot remove a referenced resource', async () => {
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
      expect(inDialog('清理资源').disabled).toBe(true)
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
    vi.mocked(adminListResources).mockResolvedValue({
      ...snapshot,
      scan_complete: false,
      metadata_complete: false,
    })
    const view = await mount()
    try {
      expect(view.host.textContent).toContain('资源索引尚未完成')
      expect(view.host.textContent).not.toContain('450 B')
      view.buttons('预览')[0]!.click()
      await nextTick()
      expect(inDialog('清理资源').disabled).toBe(true)
      expect(view.host.textContent).not.toContain('清理')
    } finally {
      view.close()
    }
  })
})

describe('reference inspection and cleanup', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    i18n.global.locale.value = 'zh-CN'
    vi.mocked(adminListResources).mockResolvedValue(snapshot)
    vi.mocked(adminCleanupResource).mockResolvedValue({ removed: true })
  })

  it('opens aggregate source counts without requesting private content', async () => {
    const view = await mount()
    try {
      view.buttons('2 处引用')[0]!.click()
      await vi.waitFor(() =>
        expect(document.querySelector('[role="dialog"] li')?.textContent).toBe('测试点2'),
      )
      expect(adminPreviewResource).not.toHaveBeenCalled()
      expect(document.querySelector('[role="dialog"] pre')).toBeNull()
    } finally {
      view.close()
    }
  })

  it('renders unknown storage metadata without inventing bytes or a date', async () => {
    vi.mocked(adminListResources).mockResolvedValue({
      ...snapshot,
      items: [
        {
          ...snapshot.items[0]!,
          size: null,
          last_modified: null,
        },
      ],
    })
    const view = await mount()
    try {
      expect(view.host.textContent).not.toContain('null B')
      expect(view.host.querySelector('tbody tr')?.textContent).toContain('—')
      view.buttons('0 处引用')[0]!.click()
      await vi.waitFor(() =>
        expect(document.querySelector('[role="dialog"]')?.textContent).toContain('未发现引用'),
      )
    } finally {
      view.close()
    }
  })

  it('refresh reads only the index', async () => {
    const view = await mount()
    try {
      view.host.querySelector<HTMLButtonElement>('button[aria-label="刷新"]')!.click()
      await vi.waitFor(() => expect(adminListResources).toHaveBeenCalledTimes(2))
      expect(vi.mocked(adminListResources).mock.calls.every(([q]) => !('refresh' in q))).toBe(true)
    } finally {
      view.close()
    }
  })

  it.each(['public', 'unknown', 'derived', 'other', 'fresh'] as const)(
    'does not allow cleaning %s records',
    async (kind) => {
      const row = { ...snapshot.items[0]!, can_cleanup: true }
      if (kind === 'unknown') row.status = 'unknown'
      if (kind === 'derived') {
        row.kind = 'thumbnail'
        row.object_key += '@w96.webp'
      }
      if (kind === 'other') {
        row.kind = 'other'
        row.object_key = 'legacy/aaaaaaaa'
      }
      if (kind === 'fresh') {
        row.kind = 'inbox'
        row.object_key = 'blobs/inbox/' + 'a'.repeat(64)
        row.can_cleanup = false
      }
      vi.mocked(adminListResources).mockResolvedValue({ ...snapshot, items: [row] })
      const view = await mount()
      try {
        if (kind === 'unknown') expect(view.host.textContent).toContain('未知')
        view.buttons(kind === 'other' || kind === 'fresh' ? '资源详情' : '预览')[0]!.click()
        await nextTick()
        expect(inDialog('清理资源').disabled).toBe(true)
        expect(adminCleanupResource).not.toHaveBeenCalled()
      } finally {
        view.close()
      }
    },
  )

  it('offers one selected key, cancels without writes and submits only after confirmation', async () => {
    const view = await mount()
    try {
      view.buttons('资源详情')[1]!.click()
      await nextTick()
      inDialog('清理资源').click()
      await nextTick()
      expect(document.querySelector('[role="alertdialog"]')?.textContent).toContain('dddddddd')
      expect(adminCleanupResource).not.toHaveBeenCalled()
      inDialog('取消', 'alertdialog').click()
      await nextTick()
      expect(adminCleanupResource).not.toHaveBeenCalled()
      inDialog('清理资源').click()
      await nextTick()
      inDialog('清理资源', 'alertdialog').click()
      await vi.waitFor(() =>
        expect(adminCleanupResource).toHaveBeenCalledExactlyOnceWith(snapshot.items[3]!.object_key),
      )
      expect(adminListResources).toHaveBeenCalledTimes(2)
    } finally {
      view.close()
    }
  })

  it('reloads after a conflict and does not retry deletion', async () => {
    vi.mocked(adminCleanupResource).mockRejectedValue(new ApiError(409, '新增引用', 409))
    const view = await mount()
    try {
      view.buttons('资源详情')[1]!.click()
      await nextTick()
      inDialog('清理资源').click()
      await nextTick()
      inDialog('清理资源', 'alertdialog').click()
      await vi.waitFor(() => expect(adminListResources).toHaveBeenCalledTimes(2))
      expect(adminCleanupResource).toHaveBeenCalledTimes(1)
      expect(document.querySelector('[role="dialog"]')).toBeNull()
    } finally {
      view.close()
    }
  })
})

describe('explicit recovery of incomplete cleanup', () => {
  const pending = {
    ...snapshot.items[0]!,
    kind: 'private' as const,
    object_key: 'blobs/private/' + 'a'.repeat(64),
    status: 'unknown' as const,
    can_cleanup: false,
    cleanup_pending: true,
    can_retry_cleanup: true,
  }
  beforeEach(() => {
    vi.resetAllMocks()
    i18n.global.locale.value = 'zh-CN'
    vi.mocked(adminListResources).mockResolvedValue({ ...snapshot, items: [pending] })
    vi.mocked(adminCleanupResource).mockResolvedValue({ removed: true })
  })
  it('shows pending metadata, not preview; cancel never starts retry, explicit confirm submits same single key', async () => {
    const view = await mount()
    try {
      expect(view.buttons('清理未完成')).toHaveLength(1)
      view.buttons('资源详情')[0]!.click()
      await nextTick()
      expect(adminPreviewResource).not.toHaveBeenCalled()
      expect(document.querySelector('[role="dialog"]')?.textContent).toContain('清理未完成')
      inDialog('继续清理').click()
      await nextTick()
      expect(document.querySelector('[role="alertdialog"]')?.textContent).toContain('aaaaaaaa')
      expect(adminCleanupResource).not.toHaveBeenCalled()
      inDialog('取消', 'alertdialog').click()
      await nextTick()
      expect(adminCleanupResource).not.toHaveBeenCalled()
      inDialog('继续清理').click()
      await nextTick()
      inDialog('继续清理', 'alertdialog').click()
      await vi.waitFor(() =>
        expect(adminCleanupResource).toHaveBeenCalledExactlyOnceWith(pending.object_key, true),
      )
      expect(adminListResources).toHaveBeenCalledTimes(2)
    } finally {
      view.close()
    }
  })
  it.each(['ineligible', 'public', 'thumbnail', 'referenced', 'incomplete'] as const)(
    'does not continue when %s',
    async (why) => {
      let row: ResourceItem = { ...pending }
      if (why === 'ineligible') row.can_retry_cleanup = false
      if (why === 'public') row = { ...row, kind: 'public' }
      if (why === 'thumbnail') row = { ...row, kind: 'thumbnail' }
      if (why === 'referenced') row.reference_count = 1
      vi.mocked(adminListResources).mockResolvedValue({
        ...snapshot,
        items: [row],
        scan_complete: why !== 'incomplete',
      })
      const view = await mount()
      try {
        view.buttons('资源详情')[0]!.click()
        await nextTick()
        expect(inDialog('继续清理').disabled).toBe(true)
        expect(adminCleanupResource).not.toHaveBeenCalled()
      } finally {
        view.close()
      }
    },
  )
  it('does not resume automatically after an uncertain result', async () => {
    vi.mocked(adminCleanupResource).mockRejectedValue(new ApiError(503, '清理未完成', 503))
    const view = await mount()
    try {
      view.buttons('资源详情')[0]!.click()
      await nextTick()
      inDialog('继续清理').click()
      await nextTick()
      inDialog('继续清理', 'alertdialog').click()
      await vi.waitFor(() => expect(adminListResources).toHaveBeenCalledTimes(2))
      expect(adminCleanupResource).toHaveBeenCalledTimes(1)
      expect(view.buttons('清理未完成')).toHaveLength(1)
      expect(document.querySelector('[role="alertdialog"]')).toBeNull()
    } finally {
      view.close()
    }
  })
})
