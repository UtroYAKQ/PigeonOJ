import { createApp } from 'vue'
import { describe, expect, it, vi } from 'vitest'

const { loadAsync, error } = vi.hoisted(() => ({ loadAsync: vi.fn(), error: vi.fn() }))
vi.mock('jszip', () => ({ default: { loadAsync } }))
vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key: string, args?: { name?: string }) => args?.name ? key + ':' + args.name : key }),
}))
vi.mock('@/components/ui/button', () => ({
  Button: { template: '<button><slot /></button>' },
}))
vi.mock('@/utils/feedback', () => ({ message: { error, success: vi.fn() } }))

import TestCaseImporter from './TestCaseImporter.vue'

async function importOutput(bytes: Uint8Array, sqliteOutput: boolean) {
  error.mockClear()
  loadAsync.mockResolvedValue({
    files: {
      '1.in': { async: async () => new TextEncoder().encode('SELECT 1;') },
      '1.out': { async: async () => bytes },
    },
  })
  const imported = vi.fn()
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp(TestCaseImporter, { sqliteOutput, onImported: imported })
  app.mount(host)
  try {
    const input = host.querySelector('input')!
    Object.defineProperty(input, 'files', { value: [new File(['zip'], 'tests.zip')] })
    input.dispatchEvent(new Event('change'))
    await vi.waitFor(() => expect(imported.mock.calls.length + error.mock.calls.length).toBe(1))
    return imported
  } finally {
    app.unmount()
    host.remove()
  }
}

describe('SQLite .out 导入', () => {
  it('保留 UTF-8 BOM、原始行尾与空白', async () => {
    const raw = '\ufeff1|中文 \r\n2\t'
    const imported = await importOutput(new TextEncoder().encode(raw), true)
    expect(imported).toHaveBeenCalledWith([expect.objectContaining({ expected_output: raw })])
  })

  it('拒绝无效 UTF-8，不静默替换字节', async () => {
    const imported = await importOutput(Uint8Array.of(0xff), true)
    expect(imported).not.toHaveBeenCalled()
    expect(error).toHaveBeenCalledWith('problems.sqlite.invalidOutEncoding:1.out')
  })

  it('不改变普通题的导入方式', async () => {
    const imported = await importOutput(new TextEncoder().encode('\ufeff1\r\n'), false)
    expect(imported).toHaveBeenCalledWith([expect.objectContaining({ expected_output: '1\r\n' })])
  })
})
