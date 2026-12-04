import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { Submission } from '@/types'

const lifecycle = vi.hoisted(() => ({ cleanup: undefined as (() => void) | undefined }))

vi.mock('vue-i18n', () => ({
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

  it('运行中按 2s 轮询，隐藏时暂停，恢复可见立即补拉', async () => {
    const fetcher = vi.fn().mockResolvedValue({ status: 'judging' } as unknown as Submission)
    const { load } = useSubmissionPolling(fetcher)

    await load()
    expect(fetcher).toHaveBeenCalledTimes(1)

    await vi.advanceTimersByTimeAsync(2000)
    expect(fetcher).toHaveBeenCalledTimes(2)

    setVisibility('hidden')
    await vi.advanceTimersByTimeAsync(20000)
    expect(fetcher).toHaveBeenCalledTimes(2)

    setVisibility('visible')
    await vi.advanceTimersByTimeAsync(0)
    expect(fetcher).toHaveBeenCalledTimes(3)
  })
})