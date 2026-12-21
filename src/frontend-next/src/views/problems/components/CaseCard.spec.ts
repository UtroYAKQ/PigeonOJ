import { createApp, h, nextTick, ref } from 'vue'
import type { Component } from 'vue'
import { describe, expect, it, vi } from 'vitest'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@lucide/vue', () => ({
  ChevronDown: { template: '<span />' },
  ChevronUp: { template: '<span />' },
  Plus: { template: '<span />' },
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

vi.mock('@/components/problem/TestCaseImporter.vue', () => ({
  default: { template: '<div />' },
}))

import CaseCard from './CaseCard.vue'
import SamplesSection from './SamplesSection.vue'
import TestCasesSection from './TestCasesSection.vue'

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

describe('CaseCard 输出文件', () => {
  it.each([null, ''])('区分无 .out 与空文件，当前值为 %s', (output) => {
    const update = vi.fn()
    const { host, unmount } = mountCard({ optionalOutput: true, output, 'onUpdate:output': update })
    const toggle = host.querySelector<HTMLInputElement>('input[type="checkbox"]')!
    expect(toggle.checked).toBe(output !== null)
    expect(host.querySelectorAll('textarea')).toHaveLength(output === null ? 1 : 2)
    toggle.click()
    expect(update).toHaveBeenCalledWith(output === null ? '' : null)
    unmount()
  })
})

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
    expect(host.querySelector('input[type="checkbox"]')).toBeNull()
    expect(host.textContent).not.toContain('problems.create.expandContent')
    unmount()
  })
})

type Draft = Record<string, string | number | null>

const sections: Array<{ component: Component; button: string; draft: Draft; outputKey: string }> = [
  {
    component: TestCasesSection,
    button: 'problems.create.addCase',
    draft: { name: '1', input: 'existing input', expected_output: '', sort_order: 1 },
    outputKey: 'expected_output',
  },
  {
    component: SamplesSection,
    button: 'problems.create.addSample',
    draft: { input: 'existing input', output: '', explanation: '' },
    outputKey: 'output',
  },
]

describe.each(sections)('手工新增 ($button)', ({ component, button, draft, outputKey }) => {
  it.each([true, false])('新增记录只改变当次新增的输出默认值（可选输出：%s）', async (optionalOutput) => {
    const rows = ref<Draft[]>([{ ...draft }])
    const host = document.createElement('div')
    document.body.appendChild(host)
    const app = createApp({
      render: () => h(component, {
        modelValue: rows.value,
        optionalOutput,
        'onUpdate:modelValue': (value: Draft[]) => { rows.value = value },
      }),
    })
    app.mount(host)

    try {
      const add = [...host.querySelectorAll('button')].find((item) => item.textContent?.includes(button))
      expect(add).toBeDefined()
      add!.click()
      await nextTick()

      expect(rows.value[0]).toEqual(draft)
      expect(rows.value).toHaveLength(2)
      expect(rows.value[1]?.[outputKey]).toBe(optionalOutput ? null : '')

      const toggles = host.querySelectorAll<HTMLInputElement>('input[type="checkbox"]')
      expect(toggles).toHaveLength(optionalOutput ? 2 : 0)
      if (optionalOutput) {
        expect(toggles[0]?.checked).toBe(true)
        expect(toggles[1]?.checked).toBe(false)
        toggles[1]!.click()
        await nextTick()
        expect(rows.value[1]?.[outputKey]).toBe('')
      }
    } finally {
      app.unmount()
      host.remove()
    }
  })
})
