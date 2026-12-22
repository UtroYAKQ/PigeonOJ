import { createApp } from 'vue'
import { describe, expect, it, vi } from 'vitest'

const { loadAsync, error } = vi.hoisted(() => ({ loadAsync: vi.fn(), error: vi.fn() }))
vi.mock('jszip', () => ({ default: { loadAsync } }))
vi.mock('vue-i18n', () => ({
  useI18n: () => ({
    t: (key: string, args?: { name?: string }) => (args?.name ? key + ':' + args.name : key),
  }),
}))
vi.mock('@/components/ui/button', () => ({
  Button: { template: '<button><slot /></button>' },
}))
vi.mock('@/utils/feedback', () => ({ message: { error, success: vi.fn() } }))

import TestCaseImporter from './TestCaseImporter.vue'

async function selectZip(file: File, sqliteOutput: boolean) {
  error.mockClear()
  const imported = vi.fn()
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp(TestCaseImporter, { sqliteOutput, onImported: imported })
  app.mount(host)
  try {
    const input = host.querySelector('input')!
    Object.defineProperty(input, 'files', { value: [file] })
    input.dispatchEvent(new Event('change'))
    await vi.waitFor(() => expect(imported.mock.calls.length + error.mock.calls.length).toBe(1))
    return imported
  } finally {
    app.unmount()
    host.remove()
  }
}

function importFiles(files: Record<string, Uint8Array>, sqliteOutput: boolean) {
  loadAsync.mockResolvedValue({
    files: Object.fromEntries(
      Object.entries(files).map(([name, bytes]) => [name, { async: async () => bytes }]),
    ),
  })
  return selectZip(new File(['zip'], 'tests.zip'), sqliteOutput)
}

function importOutput(bytes: Uint8Array, sqliteOutput: boolean) {
  return importFiles(
    { '1.in': new TextEncoder().encode('SELECT 1;'), '1.out': bytes },
    sqliteOutput,
  )
}

describe('测试点文件大小限制', () => {
  const MiB = 1024 * 1024

  it('接受与后端一致的 8 MiB .in 和 .out', async () => {
    const bytes = new Uint8Array(8 * MiB).fill(0x61)
    const imported = await importFiles({ '1.in': bytes, '1.out': bytes }, false)
    expect(imported).toHaveBeenCalledTimes(1)
    const [item] = imported.mock.calls[0]![0]
    expect(item.input.length).toBe(8 * MiB)
    expect(item.expected_output.length).toBe(8 * MiB)
    expect(error).not.toHaveBeenCalled()
  })

  it('实际 ZIP 文件通过文件选择入口导入超过旧限制的测试点', async () => {
    const { default: RealZip } = await vi.importActual<{ default: typeof import('jszip') }>('jszip')
    const zip = new RealZip()
    zip.file('1.in', 'a'.repeat(3 * MiB))
    zip.file('1.out', 'ok\n')
    const payload = await zip.generateAsync({ type: 'arraybuffer', compression: 'DEFLATE' })
    loadAsync.mockImplementation((file: File) => RealZip.loadAsync(file))
    const imported = await selectZip(new File([payload], 'tests.zip'), false)
    expect(imported).toHaveBeenCalledWith([
      expect.objectContaining({ input: 'a'.repeat(3 * MiB), expected_output: 'ok\n' }),
    ])
    expect(error).not.toHaveBeenCalled()
  })

  it('单文件超限时显示文件名：包括 .in 和 .out', async () => {
    for (const name of ['1.in', '1.out']) {
      const files = {
        '1.in': Uint8Array.of(0x61),
        '1.out': Uint8Array.of(0x61),
        [name]: new Uint8Array(8 * MiB + 1),
      }
      const imported = await importFiles(files, false)
      expect(imported).not.toHaveBeenCalled()
      expect(error).toHaveBeenCalledWith('problems.create.zipFileTooLarge:' + name)
    }
  })

  it('拒绝替换无效 UTF-8 后超过后端 UTF-8 字节上限的内容', async () => {
    const imported = await importOutput(new Uint8Array(3 * MiB).fill(0xff), false)
    expect(imported).not.toHaveBeenCalled()
    expect(error).toHaveBeenCalledWith('problems.create.zipFileTooLarge:1.out')
  })

  it('累计解压量超过 100 MiB 时使用总大小错误', async () => {
    const bytes = new Uint8Array(8 * MiB).fill(0x61)
    const files: Record<string, Uint8Array> = {}
    for (let i = 1; i <= 7; i++) {
      files[i + '.in'] = bytes
      files[i + '.out'] = bytes
    }
    const imported = await importFiles(files, false)
    expect(imported).not.toHaveBeenCalled()
    expect(error).toHaveBeenCalledWith('problems.create.zipExpandedTooLarge')
  })
})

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
