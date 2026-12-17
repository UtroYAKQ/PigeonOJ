import { createApp } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { expect, it, vi } from 'vitest'

import { apiRequest, downloadBinary } from '@/api/http'
import { i18n } from '@/i18n'
import AdminHomeworkDetailView from './AdminHomeworkDetailView.vue'

vi.mock('@/api/http', () => ({ apiRequest: vi.fn(), downloadBinary: vi.fn() }))

it('loads completion only in its tab and exports the current assignment through the download helper', async () => {
  const id = 'sample-homework'
  const detailPath = `/admin/homeworks/${id}`
  vi.mocked(apiRequest).mockImplementation(async (_method, url) => {
    if (url === detailPath) return {
      id, title: '第 4 周作业', team_name: '算法练习', starts_at: '2026-12-15T00:00:00Z',
      due_at: '2026-12-22T00:00:00Z', allow_late: true, status: 'active', problem_count: 3,
      assigned_count: 3, submitted_count: 2, completed_count: 1, instructions: '按时完成练习。',
    }
    if (url === `${detailPath}/progress?page=1&page_size=20`) return {
      items: [
        { user_id: 'u1', nickname: '甲同学', submitted_problems: 3, solved_problems: 3, submission_count: 5, late: false, last_submitted_at: null },
        { user_id: 'u2', nickname: '乙同学', submitted_problems: 1, solved_problems: 0, submission_count: 1, late: true, last_submitted_at: null },
        { user_id: 'u3', nickname: '丙同学', submitted_problems: 0, solved_problems: 0, submission_count: 0, late: false, last_submitted_at: null },
      ],
      total: 3,
    }
    throw new Error(url)
  })
  vi.mocked(downloadBinary).mockResolvedValue()
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/admin/homeworks/:id', name: 'admin-homework-detail', component: AdminHomeworkDetailView }],
  })
  await router.push(detailPath)
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp(AdminHomeworkDetailView).use(router).use(i18n)
  try {
    app.mount(host)
    await vi.waitFor(() => expect(host.textContent).toContain('按时完成练习。'))
    expect(apiRequest).toHaveBeenCalledTimes(1)
    const progressTab = [...host.querySelectorAll<HTMLButtonElement>('[role="tab"]')]
      .find((button) => button.textContent?.trim() === '完成情况')!
    progressTab.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, button: 0 }))
    await vi.waitFor(() => expect(host.querySelectorAll('tbody tr')).toHaveLength(3))
    const [completed, attempted, notSubmitted] = [...host.querySelectorAll('tbody tr')]
    expect(completed?.textContent).toContain('已完成')
    expect(attempted?.textContent).toContain('已提交未完成')
    expect(notSubmitted?.textContent).toContain('未提交')
    const exportButton = [...host.querySelectorAll('button')]
      .find((button) => button.textContent?.trim() === '导出 CSV')!
    exportButton.click()
    expect(downloadBinary).toHaveBeenCalledExactlyOnceWith(
      `${detailPath}/progress.csv?lang=zh`, `homework-${id}-progress.csv`,
    )
  } finally {
    app.unmount()
    host.remove()
  }
})
