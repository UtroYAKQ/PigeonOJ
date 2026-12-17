import { createApp, h } from 'vue'
import { expect, it } from 'vitest'

import { TooltipProvider } from '@/components/ui/tooltip'
import { i18n } from '@/i18n'
import ProblemSetArrangeTable from './ProblemSetArrangeTable.vue'

it('keeps title space inside the scrollable arrangement list', () => {
  const title = '用动态规划计算网格中的路径数量'
  const host = document.createElement('div')
  host.style.width = '360px'
  document.body.appendChild(host)
  const app = createApp({
    render: () =>
      h(TooltipProvider, null, {
        default: () =>
          h(ProblemSetArrangeTable, {
            items: [
              {
                problem_id: 'p1',
                title,
                difficulty: 2,
                time_limit_ms: 1000,
                memory_limit_mb: 256,
                sort_order: 0,
              },
            ],
            total: 1,
          }),
      }),
  }).use(i18n)

  try {
    app.mount(host)
    const scroller = host.querySelector('.overflow-auto')
    const content = scroller?.firstElementChild as HTMLElement | undefined
    expect(content?.style.minWidth).toBe('640px')

    const [header, row] = Array.from(
      content!.querySelectorAll<HTMLElement>('[style*="grid-template-columns"]'),
    )
    expect(header!.style.gridTemplateColumns).toBe(row!.style.gridTemplateColumns)
    expect(row!.children[1]?.textContent?.trim()).toBe(title)
  } finally {
    app.unmount()
    host.remove()
  }
})
