import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/api/http'
import { message } from '@/utils/feedback'
import type { Submission } from '@/types'

const lifecycle = vi.hoisted(() => ({ cleanup: undefined as (() => void) | undefined }))

vi.mock('vue-i18n', async (original) => ({
  ...await original<typeof import('vue-i18n')>(),
  useI18n: () => ({ t: (key: string) => key }),
}))
vi.mock('@/utils/feedback', () => ({
  message: { error: vi.fn() },
}))
vi.mock('vue', async (importOriginal) => {
  const actual = await importOriginal<typeof import('vue')>()
  return {
    ...actual,
    onBeforeUnmount: (fn: () => void) => {
      lifecycle.cleanup = fn
    },
  }
})

import { useSubmissionPolling } from './useSubmissionPolling'

let visibility: DocumentVisibilityState = 'visible'

function setVisibility(value: DocumentVisibilityState): void {
  visibility = value
  document.dispatchEvent(new Event('visibilitychange'))
}

describe('useSubmissionPolling', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.mocked(message.error).mockClear()
    visibility = 'visible'
    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      get: () => visibility,
    })
  })

  afterEach(() => {
    lifecycle.cleanup?.()
    lifecycle.cleanup = undefined
    vi.useRealTimers()
  })

  it('本人提交只在首次和终态读取完整详情', async () => {
    const detail = vi.fn()
      .mockResolvedValueOnce({ status: 'pending', code: 'sample' })
      .mockResolvedValueOnce({ status: 'accepted', score: 100 })
    const status = vi.fn()
      .mockResolvedValueOnce({ status: 'judging' })
      .mockResolvedValueOnce({ status: 'accepted' })
    const { submission, load } = useSubmissionPolling(detail, status)
    await load()
    await vi.advanceTimersByTimeAsync(1000)
    expect(detail).toHaveBeenCalledTimes(1)
    expect(submission.value).toMatchObject({ status: 'judging', code: 'sample' })
    await vi.advanceTimersByTimeAsync(1000)
    expect(status).toHaveBeenCalledTimes(2)
    expect(detail).toHaveBeenCalledTimes(2)
    expect(submission.value?.score).toBe(100)
  })

  it('前两次 1s，之后固定 2s，隐藏时暂停，恢复可见立即补拉', async () => {
    const fetcher = vi.fn().mockResolvedValue({ status: 'judging' } as unknown as Submission)
    const { load } = useSubmissionPolling(fetcher)

    await load()
    expect(fetcher).toHaveBeenCalledTimes(1)

    await vi.advanceTimersByTimeAsync(999)
    expect(fetcher).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1)
    expect(fetcher).toHaveBeenCalledTimes(2)
    await vi.advanceTimersByTimeAsync(999)
    expect(fetcher).toHaveBeenCalledTimes(2)
    await vi.advanceTimersByTimeAsync(1)
    expect(fetcher).toHaveBeenCalledTimes(3)
    await vi.advanceTimersByTimeAsync(1999)
    expect(fetcher).toHaveBeenCalledTimes(3)
    await vi.advanceTimersByTimeAsync(1)
    expect(fetcher).toHaveBeenCalledTimes(4)
    await vi.advanceTimersByTimeAsync(20000)
    expect(fetcher).toHaveBeenCalledTimes(14)

    setVisibility('hidden')
    await vi.advanceTimersByTimeAsync(20000)
    expect(fetcher).toHaveBeenCalledTimes(14)

    setVisibility('visible')
    await vi.advanceTimersByTimeAsync(0)
    expect(fetcher).toHaveBeenCalledTimes(15)
  })

  it('retries a transient verdict read with backoff, without repeating notifications or submitting again', async () => {
    const unavailable = new ApiError(5000, 'unavailable', 503)
    const detail = vi.fn()
      .mockResolvedValueOnce({ status: 'pending' })
      .mockRejectedValueOnce(unavailable)
      .mockRejectedValueOnce(unavailable)
      .mockResolvedValue({ status: 'accepted' })
    const { submission, load } = useSubmissionPolling(detail)
    await load()
    await vi.advanceTimersByTimeAsync(3000)
    expect(detail).toHaveBeenCalledTimes(3)
    expect(submission.value?.status).toBe('pending')
    expect(message.error).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(4999)
    expect(detail).toHaveBeenCalledTimes(3)
    await vi.advanceTimersByTimeAsync(1)
    expect(submission.value?.status).toBe('accepted')
    await vi.advanceTimersByTimeAsync(60000)
    expect(detail).toHaveBeenCalledTimes(4)
  })

  it('recovers from transient first read; hidden tabs and unmounted pages do not run retries', async () => {
    const fetcher = vi.fn().mockRejectedValueOnce(new ApiError(5000, 'offline')).mockResolvedValue({ status: 'judging' })
    const { load } = useSubmissionPolling(fetcher)
    await load()
    setVisibility('hidden')
    await vi.advanceTimersByTimeAsync(60000)
    expect(fetcher).toHaveBeenCalledTimes(1)
    setVisibility('visible')
    await vi.advanceTimersByTimeAsync(0)
    expect(fetcher).toHaveBeenCalledTimes(2)
    lifecycle.cleanup?.()
    await vi.advanceTimersByTimeAsync(60000)
    expect(fetcher).toHaveBeenCalledTimes(2)
  })

  it.each([401, 403, 404])('never retries or preserves data after HTTP %i', async (status) => {
    const fetcher = vi.fn().mockResolvedValueOnce({ status: 'pending', code: 'example' })
      .mockRejectedValue(new ApiError(2003, 'not available', status))
    const { load, submission } = useSubmissionPolling(fetcher)
    await load()
    await vi.advanceTimersByTimeAsync(2000)
    setVisibility('hidden')
    setVisibility('visible')
    await vi.advanceTimersByTimeAsync(60000)
    expect(fetcher).toHaveBeenCalledTimes(2)
    expect(submission.value).toBeNull()
  })

  it('preserves an already final verdict on a temporary manual refresh failure', async () => {
    const fetcher = vi.fn().mockResolvedValueOnce({ status: 'accepted' })
      .mockRejectedValueOnce(new ApiError(5000, 'unavailable', 503))
    const { load, refreshNow, submission } = useSubmissionPolling(fetcher)
    await load()
    refreshNow()
    await vi.advanceTimersByTimeAsync(60000)
    expect(fetcher).toHaveBeenCalledTimes(2)
    expect(submission.value?.status).toBe('accepted')
  })
})
