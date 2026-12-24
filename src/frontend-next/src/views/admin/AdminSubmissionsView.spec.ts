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
        id: 'b1f01522-0000-4000-8000-000000000002',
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
      expect(host.querySelector('tbody td:nth-child(3)')?.textContent).toContain('A + B'),
    )

    const table = host.querySelector<HTMLElement>('[data-slot="table-container"]')!
    const headers = Array.from(table.querySelectorAll('thead th'), (th) => th.textContent?.trim())
    expect(headers.slice(2, 4)).toEqual(['题目', '提交来源'])

    // The text tracks get their own readable minimums; compact metadata stays fixed.
    const widths = Array.from(table.querySelectorAll('col'), (col) => col.style.width)
    expect(widths.map((w, index) => w.includes('cqi') ? index : -1).filter(i => i >= 0))
      .toEqual([2, 4, 5])
    const fixed = widths.filter(w => w.endsWith('px')).reduce((sum, w) => sum + parseFloat(w), 0)
    expect(widths.slice(0, 2)).toEqual(['104px', '104px'])
    expect(parseFloat(table.style.minWidth) - fixed).toBe(548)
    expect(table.querySelector('tbody td:nth-child(1)')?.textContent).toBe('#b1f01522')
    expect(table.querySelector('tbody td:nth-child(2)')?.textContent).toBe('#d7ab5bb3')
  } finally {
    app.unmount()
    host.remove()
  }
})
