import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { canPrefetch, createIntentPrefetch } from './prefetch'

const mouse = { pointerType: 'mouse' } as PointerEvent

describe('intent-based route prefetch', () => {
  const originalConnection = Object.getOwnPropertyDescriptor(navigator, 'connection')

  function connection(value: { saveData?: boolean; effectiveType?: string } | undefined) {
    Object.defineProperty(navigator, 'connection', { configurable: true, value })
  }

  beforeEach(() => {
    vi.useFakeTimers()
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
    vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true)
    connection({ effectiveType: '4g', saveData: false })
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.useRealTimers()
    if (originalConnection) Object.defineProperty(navigator, 'connection', originalConnection)
    else Reflect.deleteProperty(navigator, 'connection')
  })

  it('does not speculatively use offline, hidden, save-data or slower connections', () => {
    expect(canPrefetch()).toBe(true)
    for (const effectiveType of ['slow-2g', '2g', '3g']) {
      connection({ effectiveType })
      expect(canPrefetch()).toBe(false)
    }
    connection({ effectiveType: '4g', saveData: true })
    expect(canPrefetch()).toBe(false)
    connection(undefined)
    expect(canPrefetch()).toBe(true)
    vi.mocked(Object.getOwnPropertyDescriptor(navigator, 'onLine')!.get!).mockReturnValue(false)
    expect(canPrefetch()).toBe(false)
    vi.mocked(Object.getOwnPropertyDescriptor(navigator, 'onLine')!.get!).mockReturnValue(true)
    vi.mocked(Object.getOwnPropertyDescriptor(document, 'visibilityState')!.get!).mockReturnValue('hidden')
    expect(canPrefetch()).toBe(false)
  })

  it('waits for mouse intent, cancels transient hover, and never duplicates a successful load', async () => {
    const load = vi.fn(async (_key: string) => {})
    const prefetch = createIntentPrefetch(load)
    prefetch.hover('/problems/list', mouse)
    await vi.advanceTimersByTimeAsync(119)
    expect(load).not.toHaveBeenCalled()
    prefetch.cancel()
    await vi.advanceTimersByTimeAsync(300)
    expect(load).not.toHaveBeenCalled()

    prefetch.hover('/contests/list', { pointerType: 'touch' } as PointerEvent)
    await vi.advanceTimersByTimeAsync(200)
    expect(load).not.toHaveBeenCalled()

    prefetch.hover('/contests/list', mouse)
    await vi.advanceTimersByTimeAsync(120)
    expect(load).toHaveBeenCalledOnce()
    expect(load).toHaveBeenCalledWith('/contests/list')
    prefetch.warm('/contests/list')
    await vi.advanceTimersByTimeAsync(120)
    expect(load).toHaveBeenCalledOnce()
  })

  it('checks the network again before delayed prefetch and makes failed imports retryable', async () => {
    const load = vi.fn(async (_key: string) => {}).mockRejectedValueOnce(new Error('temporary failure'))
    const prefetch = createIntentPrefetch(load)
    prefetch.hover('/problems/list', mouse)
    connection({ saveData: true })
    await vi.advanceTimersByTimeAsync(120)
    expect(load).not.toHaveBeenCalled()

    connection({ effectiveType: '4g' })
    prefetch.warm('/problems/list')
    await vi.advanceTimersByTimeAsync(0)
    expect(load).toHaveBeenCalledTimes(1)
    prefetch.warm('/problems/list')
    await vi.advanceTimersByTimeAsync(0)
    expect(load).toHaveBeenCalledTimes(2)
  })

  it('warms only keyboard-visible focus, not a pointer-triggered focus', async () => {
    const load = vi.fn(async (_key: string) => {})
    const prefetch = createIntentPrefetch(load)
    const button = document.createElement('button')
    const matches = vi.spyOn(button, 'matches').mockReturnValue(false)
    const event = { currentTarget: button } as unknown as FocusEvent
    prefetch.focus('/teams/mine', event)
    await vi.advanceTimersByTimeAsync(0)
    expect(load).not.toHaveBeenCalled()
    matches.mockReturnValue(true)
    prefetch.focus('/teams/mine', event)
    await vi.advanceTimersByTimeAsync(0)
    expect(load).toHaveBeenCalledWith('/teams/mine')
  })
})
