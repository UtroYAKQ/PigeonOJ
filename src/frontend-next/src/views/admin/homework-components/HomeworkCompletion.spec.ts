import { createApp, h, reactive } from 'vue'
import { expect, it } from 'vitest'

import { i18n } from '@/i18n'
import HomeworkCompletion from './HomeworkCompletion.vue'

it('shows completed versus assigned and distinguishes submitted, including an empty roster', async () => {
  const counts = reactive({ assigned: 8, submitted: 5, completed: 2 })
  const host = document.createElement('div')
  const app = createApp({ render: () => h(HomeworkCompletion, counts) }).use(i18n)
  try {
    app.mount(host)
    const fill = () => host.querySelector<HTMLElement>('[aria-hidden="true"] > div')?.style.width
    expect(host.textContent).toContain('已完成 2/8')
    expect(host.textContent).toContain('已提交 5')
    expect(fill()).toBe('25%')

    counts.assigned = counts.submitted = counts.completed = 0
    await Promise.resolve()
    expect(host.textContent).toContain('已完成 0/0')
    expect(fill()).toBe('0%')
  } finally {
    app.unmount()
  }
})
