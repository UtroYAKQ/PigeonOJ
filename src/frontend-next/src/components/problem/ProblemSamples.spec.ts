import { createApp, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import { describe, expect, it, vi } from 'vitest'

import { TooltipProvider } from '@/components/ui/tooltip'
import en from '@/i18n/locales/en-US'
import zh from '@/i18n/locales/zh-CN'
import type { ProblemSample } from '@/types'
import ProblemStatement from './ProblemStatement.vue'

const { copyToClipboard } = vi.hoisted(() => ({
  copyToClipboard: vi.fn(async (_text: string) => false),
}))
vi.mock('@/utils/clipboard', () => ({ copyToClipboard }))

function mountStatement(locale: 'zh-CN' | 'en-US', samples: ProblemSample[], sqlite = false) {
  const host = document.createElement('div')
  const importInput = vi.fn()
  const app = createApp({
    render: () =>
      h(TooltipProvider, null, () =>
        h(ProblemStatement, {
          problem: { background: '', description: 'Example problem', samples },
          sqlite,
          allowImport: true,
          onImportInput: importInput,
        }),
      ),
  })
  app.use(createI18n({ legacy: false, locale, messages: { 'zh-CN': zh, 'en-US': en } }))
  document.body.appendChild(host)
  app.mount(host)

  return {
    host,
    importInput,
    samples: () => Array.from(host.querySelectorAll('pre'), (node) => node.textContent),
    unmount: () => {
      app.unmount()
      host.remove()
    },
  }
}

describe('ProblemStatement samples', () => {
  it.each([
    { locale: 'zh-CN' as const, noInput: '无输入', noOutput: '无输出' },
    { locale: 'en-US' as const, noInput: 'No input', noOutput: 'No output' },
  ])('distinguishes empty input and output in $locale', ({ locale, noInput, noOutput }) => {
    const view = mountStatement(locale, [{ name: '1', input: '', output: '' }])
    try {
      expect(view.samples()).toEqual([noInput, noOutput])
    } finally {
      view.unmount()
    }
  })

  it('keeps SQLite missing output hidden and sends raw empty input to copy/import', async () => {
    copyToClipboard.mockClear()
    const view = mountStatement('zh-CN', [{ name: '1', input: '', output: null }], true)
    try {
      expect(view.samples()).toEqual(['无输入'])
      expect(view.host.querySelector('[aria-label="复制"]')).not.toBeNull()

      view.host.querySelector<HTMLButtonElement>('[aria-label="复制"]')!.click()
      await nextTick()
      expect(copyToClipboard).toHaveBeenCalledExactlyOnceWith('')

      view.host.querySelector<HTMLButtonElement>('[aria-label="导入到自测输入"]')!.click()
      expect(view.importInput).toHaveBeenCalledExactlyOnceWith('')
      expect(view.samples()).toEqual(['无输入'])
    } finally {
      view.unmount()
    }
  })

  it('uses the captions icon for sample import without changing the action', () => {
    const view = mountStatement('en-US', [{ name: '1', input: '1 2\n', output: '3\n' }])
    try {
      const button = view.host.querySelector('.lucide-captions')?.closest('button')
      expect(button).not.toBeNull()
      button!.click()
      expect(view.importInput).toHaveBeenCalledExactlyOnceWith('1 2\n')
    } finally {
      view.unmount()
    }
  })

  it('does not replace whitespace-only sample input or nonempty output', () => {
    const view = mountStatement('zh-CN', [{ name: '1', input: ' \n\t', output: '0\n' }])
    try {
      expect(view.samples()).toEqual([' \n\t', '0\n'])
    } finally {
      view.unmount()
    }
  })
})
