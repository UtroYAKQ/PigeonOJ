import { createApp, h } from 'vue'
import { expect, it, vi } from 'vitest'
import { i18n } from '@/i18n'
import ProblemSetProblemsTable from './ProblemSetProblemsTable.vue'

it('keeps archived items visible but only opens an authorized row', () => {
  const host = document.createElement('div')
  const open = vi.fn()
  const archived = { problem_id: 'archived', title: 'Archived', sort_order: 0, unavailable: true, can_open: false }
  const inspectable = { problem_id: 'inspectable', title: 'Inspectable', sort_order: 1, unavailable: true, can_open: true }
  const available = { problem_id: 'available', title: 'Available', sort_order: 2, unavailable: false, can_open: true }
  const app = createApp({
    render: () => h(ProblemSetProblemsTable, {
      items: [archived, inspectable, available], total: 3,
      problemHref: (item) => "/problem-sets/s1/problems/" + item.problem_id,
    }),
  }).use(i18n)
  app.mount(host)
  try {
    const [locked, preview, active] = host.querySelectorAll('tbody tr')
    expect(locked?.textContent).toContain('Archived')
    expect(locked?.querySelector('[data-slot="badge"]')?.textContent).toMatch(/暂不可作答|Unavailable/)
    expect(locked?.hasAttribute('tabindex')).toBe(false)
    expect(locked?.querySelector('a')).toBeNull()
    for (const [row, id] of [[preview, 'inspectable'], [active, 'available']] as const) {
      const link = row?.querySelector<HTMLAnchorElement>('a')
      if (!link) throw new Error('Expected an accessible problem link')
      expect(link.getAttribute('href')).toBe('/problem-sets/s1/problems/' + id)
      expect(link.target).toBe('_blank')
      expect(link.rel).toBe('noopener')
      link.addEventListener('click', (event) => { event.preventDefault(); open(id) })
    }
    locked?.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    locked?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    expect(open).not.toHaveBeenCalled()
    preview?.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    active?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    expect(open).toHaveBeenNthCalledWith(1, "inspectable")
    expect(open).toHaveBeenNthCalledWith(2, "available")
  } finally {
    app.unmount()
  }
})


it('shows centered team attempt counts, distinguishes zero from missing and preserves authorization', () => {
  const host = document.createElement('div')
  const rows = [
    { problem_id: 'a', title: 'A', sort_order: 0, accepted_count: 2, submission_count: 5 },
    { problem_id: 'b', title: 'B', sort_order: 1, accepted_count: 0, submission_count: 0 },
    { problem_id: 'c', title: 'C', sort_order: 2 },
    { problem_id: 'd', title: 'D', sort_order: 3, can_open: false, accepted_count: 4, submission_count: 8 },
  ]
  for (const showTeamStats of [true, false]) {
    const app = createApp({ render: () => h(ProblemSetProblemsTable, {
      items: rows, total: rows.length, showTeamStats, problemHref: () => undefined,
    }) }).use(i18n)
    app.mount(host)
    try {
      const headers = [...host.querySelectorAll('th')]
      const index = headers.findIndex((el) => /^(通过次数 \/ 提交次数|Accepted \/ Submissions)$/.test(el.textContent?.trim() ?? ''))
      if (showTeamStats) {
        expect(index).toBeGreaterThan(0)
        expect(headers[index]?.classList).toContain('text-center')
        const cells = [...host.querySelectorAll('tbody tr')].map((row) => row.querySelectorAll('td')[index])
        expect(cells.map((cell) => cell?.textContent?.trim())).toEqual(['2/5', '0/0', '--', '--'])
        expect(cells.every((cell) => cell?.classList.contains('text-center'))).toBe(true)
      } else {
        expect(index).toBe(-1)
      }
    } finally {
      app.unmount()
    }
  }
})
