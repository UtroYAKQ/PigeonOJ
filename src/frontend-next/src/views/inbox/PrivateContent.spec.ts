import { createApp, h, nextTick, ref } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@/api/inbox', () => ({ inbox: { image: vi.fn() } }))
vi.mock('@/components/ui/dialog', () => ({
  Dialog: { template: '<div><slot /></div>' },
  DialogContent: { template: '<div><slot /></div>' },
  DialogTitle: { template: '<div><slot /></div>' },
  DialogDescription: { template: '<div><slot /></div>' },
}))

import { inbox } from '@/api/inbox'
import PrivateContent from './PrivateContent.vue'

class FakeObserver {
  static latest: FakeObserver
  targets = new Set<Element>()
  constructor(private callback: IntersectionObserverCallback) {
    FakeObserver.latest = this
  }
  observe = (target: Element) => {
    this.targets.add(target)
  }
  unobserve = (target: Element) => {
    this.targets.delete(target)
  }
  disconnect = () => {
    this.targets.clear()
  }
  show(target: Element, isIntersecting = true) {
    expect(this.targets.has(target)).toBe(true)
    this.callback(
      [{ target, isIntersecting } as IntersectionObserverEntry],
      this as unknown as IntersectionObserver,
    )
  }
}
const image = vi.mocked(inbox.image)
const blob = new Blob(['bytes'], { type: 'image/png' })
const unauthorized = Object.assign(new Error('forbidden'), { httpStatus: 403 })
const networkError = new Error('network unavailable')
let serial = 0
let dispose: (() => void) | undefined

function mount(content = '![image](attachment:0)', count = 1) {
  const id = ref('message-a')
  const body = ref(content)
  const loaded = vi.fn()
  const host = document.createElement('div')
  document.body.append(host)
  const app = createApp({
    setup: () => () =>
      h(PrivateContent, { id: id.value, content: body.value, count, onLoaded: loaded }),
  })
  app.mount(host)
  dispose = () => {
    app.unmount()
    host.remove()
    dispose = undefined
  }
  const imgs = () => Array.from(host.querySelectorAll<HTMLImageElement>('img[data-attachment]'))
  return { host, imgs, id, body, loaded }
}

async function settle() {
  await vi.advanceTimersByTimeAsync(0)
  await nextTick()
}

describe('PrivateContent', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.stubGlobal('IntersectionObserver', FakeObserver)
    image.mockReset()
    serial = 0
    vi.stubGlobal(
      'URL',
      Object.assign(class extends URL {}, {
        createObjectURL: vi.fn(() => `blob:mock-${++serial}`),
        revokeObjectURL: vi.fn(),
      }),
    )
  })
  afterEach(() => {
    dispose?.()
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('automatically fetches visible attachments only and clicking a loaded image enlarges it', async () => {
    image.mockResolvedValue(blob)
    const { imgs, host, loaded } = mount('![first](attachment:0) ![second](attachment:1)', 2)
    const [first, second] = imgs()
    expect(image).not.toHaveBeenCalled()
    FakeObserver.latest.show(first!)
    await settle()
    expect(image).toHaveBeenCalledTimes(1)
    expect(image).toHaveBeenCalledWith('message-a', 0, expect.any(AbortSignal))
    expect(first!.src).toBe('blob:mock-1')
    expect(second!.hasAttribute('src')).toBe(false)
    first!.dispatchEvent(new Event('load'))
    expect(loaded).toHaveBeenCalledOnce()
    first!.click()
    await nextTick()
    expect(host.querySelector('img:not([data-attachment])')?.getAttribute('src')).toBe(
      'blob:mock-1',
    )
    expect(image).toHaveBeenCalledTimes(1)
  })

  it('retries a transient failure without a click, deduplicating identical attachment requests', async () => {
    image
      .mockRejectedValueOnce(networkError)
      .mockRejectedValueOnce(networkError)
      .mockResolvedValue(blob)
    const { imgs } = mount('![first](attachment:0) ![same](attachment:0)')
    const [first, same] = imgs()
    FakeObserver.latest.show(first!)
    FakeObserver.latest.show(same!)
    await settle()
    expect(image).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(700)
    expect(image).toHaveBeenCalledTimes(2)
    await vi.advanceTimersByTimeAsync(2000)
    expect(image).toHaveBeenCalledTimes(3)
    expect(first!.src).toBe('blob:mock-1')
    expect(same!.src).toBe(first!.src)
    expect(URL.createObjectURL).toHaveBeenCalledOnce()
  })

  it('does not retry forbidden attachments or respond to reconnect automatically', async () => {
    image.mockRejectedValue(unauthorized)
    const { imgs } = mount()
    const [img] = imgs()
    FakeObserver.latest.show(img!)
    await vi.advanceTimersByTimeAsync(5000)
    window.dispatchEvent(new Event('online'))
    await settle()
    expect(image).toHaveBeenCalledTimes(1)
    expect(img!.hasAttribute('src')).toBe(false)
    expect(img!.alt).toBe('inbox.retryImage')
  })

  it('stops after a bounded retry cycle and resumes visible failures on reconnect', async () => {
    image.mockRejectedValue(networkError)
    const { imgs } = mount()
    const [img] = imgs()
    FakeObserver.latest.show(img!)
    await vi.advanceTimersByTimeAsync(8000)
    expect(image).toHaveBeenCalledTimes(3)
    expect(img!.hasAttribute('src')).toBe(false)
    image.mockResolvedValue(blob)
    window.dispatchEvent(new Event('online'))
    await settle()
    expect(image).toHaveBeenCalledTimes(4)
    expect(img!.src).toBe('blob:mock-1')
  })

  it('aborts deferred retries on unmount', async () => {
    image.mockRejectedValue(networkError)
    const { imgs } = mount()
    FakeObserver.latest.show(imgs()[0]!)
    await settle()
    const signal = image.mock.calls[0]![2]
    dispose?.()
    expect(signal.aborted).toBe(true)
    await vi.advanceTimersByTimeAsync(10000)
    expect(image).toHaveBeenCalledTimes(1)
    expect(URL.createObjectURL).not.toHaveBeenCalled()
  })

  it('re-observes new message content and does not reuse the previous message URL', async () => {
    image.mockResolvedValue(blob)
    const { imgs, id } = mount()
    FakeObserver.latest.show(imgs()[0]!)
    await settle()
    expect(imgs()[0]!.src).toBe('blob:mock-1')
    id.value = 'message-b'
    await nextTick()
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:mock-1')
    expect(imgs()[0]!.hasAttribute('src')).toBe(false)
    FakeObserver.latest.show(imgs()[0]!)
    await settle()
    expect(image).toHaveBeenLastCalledWith('message-b', 0, expect.any(AbortSignal))
    expect(imgs()[0]!.src).toBe('blob:mock-2')
  })

  it('auto loads if the browser does not support IntersectionObserver', async () => {
    vi.stubGlobal('IntersectionObserver', undefined)
    image.mockResolvedValue(blob)
    const { imgs } = mount()
    await settle()
    expect(imgs()[0]!.src).toBe('blob:mock-1')
  })
})
