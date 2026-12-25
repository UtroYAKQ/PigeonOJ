import { describe, expect, it, vi } from 'vitest'

vi.mock('./http', () => ({
  apiRequest: vi.fn(),
  httpClient: {},
  requestUpload: vi.fn(),
}))

import { requestUpload } from './http'
import { inbox } from './inbox'

describe('inbox multipart send', () => {
  it('sends the exact client operation UUID and optional reply target with the original images', async () => {
    const file = new File(['image'], 'sample.png', { type: 'image/png' })
    const clientMessageId = '11111111-1111-4111-8111-111111111111'
    const replyToId = '22222222-2222-4222-8222-222222222222'
    await inbox.send('peer', '![image](attachment:0)', [file], { clientMessageId, replyToId })
    const [path, form, options] = vi.mocked(requestUpload).mock.calls[0]!
    expect(path).toBe('/inbox/conversations/peer')
    expect(options).toEqual({ timeout: 180_000 })
    expect(form.get('client_message_id')).toBe(clientMessageId)
    expect(form.get('reply_to_id')).toBe(replyToId)
    expect(form.get('content')).toBe('![image](attachment:0)')
    expect(form.getAll('images')).toHaveLength(1)
    expect((form.get('images') as File).size).toBe(file.size)
    await inbox.send('peer', 'message', [], { clientMessageId })
    expect(vi.mocked(requestUpload).mock.calls[1]![1].has('reply_to_id')).toBe(false)
    expect(vi.mocked(requestUpload).mock.calls[1]![2]).toEqual({ timeout: 30_000 })
  })
})
