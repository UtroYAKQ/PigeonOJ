import { createApp, nextTick } from 'vue'
import { describe, expect, it, vi } from 'vitest'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@lucide/vue', () => ({
  ChevronDown: { template: '<span />' },
  ChevronUp: { template: '<span />' },
  Trash2: { template: '<span />' },
}))
vi.mock('@/components/common/ToneBadge.vue', () => ({ default: { template: '<span />' } }))
vi.mock('@/components/ui/button', () => ({
  Button: { template: '<button><slot /></button>' },
}))
vi.mock('@/components/ui/input', () => ({
  Input: { props: ['modelValue'], template: '<input />' },
}))
vi.mock('@/components/ui/textarea', () => ({
  Textarea: { props: ['modelValue'], template: '<textarea />' },
}))
vi.mock('@/components/ui/tooltip', () => ({
  TooltipHint: { template: '<div><slot /></div>' },
}))

import CaseCard from './CaseCard.vue'

function mountCard(props: Record<string, unknown>) {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp(CaseCard, { index: 0, input: '', output: '', ...props })
  app.mount(host)
  return {
    host,
    unmount: () => {
      app.unmount()
      host.remove()
    },
  }
}

describe('CaseCard 长内容折叠', () => {
  it('内容超过阈值时先展示截断预览，展开后才渲染完整输入框', async () => {
    const longInput = Array.from({ length: 20 }, (_, index) => `line-${index}`).join('\n')
    const { host, unmount } = mountCard({ input: longInput, output: 'ok' })

    expect(host.querySelectorAll('textarea')).toHaveLength(0)
    const preview = host.querySelector('pre')
    expect(preview?.textContent).toContain('line-0')
    expect(preview?.textContent).toContain('…')

    const toggle = [...host.querySelectorAll('button')].find((item) =>
      item.textContent?.includes('problems.create.expandContent'),
    )
    expect(toggle).toBeTruthy()
    toggle?.dispatchEvent(new Event('click'))
    await nextTick()

    expect(host.querySelectorAll('textarea')).toHaveLength(2)
    unmount()
  })

  it.each(['', ' \n\t ', '样例解释'])('按内容显示折叠的解释预览：%j', async (explanation) => {
    const { host, unmount } = mountCard({
      input: '1\n'.repeat(12),
      explanation,
      showExplanation: true,
    })
    const preview = () => host.querySelector('pre[aria-label="problems.detail.explanation"]')
    const editor = () =>
      host.querySelector('textarea[aria-label="problems.create.explanationPlaceholder"]')
    const toggle = host.querySelector<HTMLButtonElement>('button[aria-expanded]')

    if (explanation.trim()) {
      expect(preview()?.textContent).toBe(explanation)
    } else {
      expect(preview()).toBeNull()
      expect(host.textContent).not.toContain('problems.detail.explanation')
    }
    expect(editor()).toBeNull()

    toggle?.click()
    await nextTick()
    expect(editor()).not.toBeNull()
    expect(preview()).toBeNull()

    toggle?.click()
    await nextTick()
    expect(editor()).toBeNull()
    expect(Boolean(preview())).toBe(Boolean(explanation.trim()))
    unmount()
  })

  it('内容较短时直接渲染输入框', () => {
    const { host, unmount } = mountCard({ input: '1 2', output: '3' })
    expect(host.querySelectorAll('textarea')).toHaveLength(2)
    expect(host.textContent).not.toContain('problems.create.expandContent')
    unmount()
  })
})
