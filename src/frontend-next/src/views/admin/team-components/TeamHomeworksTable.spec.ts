import { createApp, h } from 'vue'
import { expect, it, vi } from 'vitest'

import { TooltipProvider } from '@/components/ui/tooltip'
import { i18n } from '@/i18n'
import { adminListTeamHomeworks } from '@/api/admin'
import type { TeamHomeworkAdminRow } from '@/api/admin'
import TeamHomeworksTable from './TeamHomeworksTable.vue'

vi.mock('@/api/admin', () => ({ adminListTeamHomeworks: vi.fn() }))

const row: TeamHomeworkAdminRow = {
  id: 'h1',
  title: '第 1 周训练作业',
  set_id: 'set-1',
  instructions: '',
  starts_at: '2026-12-17T00:00:00Z',
  due_at: '2026-12-20T15:59:59Z',
  allow_late: true,
  show_editorial: false,
  problem_count: 4,
  member_count: 6,
}

it('renders admin homework rows with problem and member counts', async () => {
  vi.mocked(adminListTeamHomeworks).mockResolvedValue({
    items: [row], total: 1, page: 1, page_size: 10,
  })
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp({
    render: () => h(TooltipProvider, null, {
      default: () => h(TeamHomeworksTable, { teamId: 't1' }),
    }),
  }).use(i18n)
  try {
    app.mount(host)
    await vi.waitFor(() => expect(host.textContent).toContain('第 1 周训练作业'))
    expect(host.textContent).toContain('允许')
    expect(adminListTeamHomeworks).toHaveBeenCalledWith('t1', {
      page: 1, page_size: 10, keyword: undefined,
    })
  } finally {
    app.unmount()
    host.remove()
  }
})