import { describe, expect, it, vi } from 'vitest'
import { requestUpload } from './http'
import { importFpsProblems, importProblems } from './problems'

vi.mock('./http', () => ({ requestUpload: vi.fn() }))

describe('problem package import', () => {
  it('sends the selected visibility for a batch', () => {
    const file = new File(['fixture'], 'problems.zip')
    importProblems(file, 'polygon', 'private')

    const [url, form] = vi.mocked(requestUpload).mock.lastCall!
    expect(url).toBe('/admin/problems/import?format=polygon&visibility=private')
    expect(form.get('file')).toBe(file)
  })

  it('preserves the public default for the FPS helper', () => {
    importFpsProblems(new File(['fixture'], 'fps.xml'))

    expect(requestUpload).toHaveBeenLastCalledWith(
      '/admin/problems/import?format=auto&visibility=public',
      expect.any(FormData),
    )
  })
})
