import { createApp, h } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { expect, it, vi } from 'vitest'

import { TooltipProvider } from '@/components/ui/tooltip'
import { i18n } from '@/i18n'
import AdminSubmissionsView from './AdminSubmissionsView.vue'

vi.mock('@/api/admin', () => ({
  adminListSubmissions: async () => ({
    items: [
      {
        id: 's1',
        problem_id: 'd7ab5bb3-0000-4000-8000-000000000001',
        problem_title: 'A + B',
        problem_scope: 'global',
        user_id: 'u1',
        nickname: 'ming',
        status: 'accepted',
        language: 'cpp',
        submit_type: 'practice',
        created_at: '2026-01-01T00:00:00Z',
      },
    ],
    total: 1,
  }),
}))

it('reserves space for the problem title before the source column on narrow screens', async () => {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:pathMatch(.*)*', component: { render: () => null } }],
  })
  await router.push('/admin/submissions')
  const host = document.createElement('div')
  host.style.width = '360px'
  document.body.appendChild(host)
  const app = createApp({
    render: () => h(TooltipProvider, null, { default: () => h(AdminSubmissionsView) }),
  })
    .use(router)
    .use(i18n)
  try {
    app.mount(host)
    await vi.waitFor(() =>
      expect(host.querySelector('tbody td:nth-child(2)')?.textContent).toContain('A + B'),
    )

    const table = host.querySelector<HTMLElement>('[data-slot="table-container"]')!
    const headers = Array.from(table.querySelectorAll('thead th'), (th) => th.textContent?.trim())
    expect(headers.slice(1, 3)).toEqual(['题目', '题目来源'])

    // jsdom 不执行布局，按渲染出的 colgroup 检查固定列之外的可用空间。
    const widths = Array.from(
      table.querySelectorAll('col'),
      (col) => parseFloat(col.style.width) || 0,
    )
    expect(widths.filter((width) => !width)).toHaveLength(1)
    const fixedWidth = widths.reduce((total, width) => total + width, 0)
    expect(parseFloat(table.style.minWidth) - fixedWidth).toBeGreaterThanOrEqual(160)
  } finally {
    app.unmount()
    host.remove()
  }
})
