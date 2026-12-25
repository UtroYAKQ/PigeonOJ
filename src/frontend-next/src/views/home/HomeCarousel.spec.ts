import { createApp, defineComponent, h, nextTick, ref } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('vue-i18n', () => ({ useI18n: () => ({ t: (key: string) => key }) }))
vi.mock('@lucide/vue', () => ({
  ChevronLeft: { template: '<span />' },
  ChevronRight: { template: '<span />' },
}))
vi.mock('@/components/ui/button', () => ({
  Button: {
    template: '<button type="button" @click="$emit(\'click\', $event)"><slot /></button>',
    emits: ['click'],
  },
}))

import HomeCarousel from './HomeCarousel.vue'
import type { SiteBanner } from '@/types'

const banners = (count: number): SiteBanner[] =>
  Array.from({ length: count }, (_, i) => ({
    title: `banner-${i}`,
    image: `/b${i}.png`,
    link: '',
  }))

function mountCarousel(items: ReturnType<typeof banners>) {
  const host = document.createElement('div')
  document.body.appendChild(host)
  const app = createApp(HomeCarousel, { banners: items })
  app.mount(host)
  return {
    host,
    unmount: () => {
      app.unmount()
      host.remove()
    },
  }
}

function visibleTitle(host: HTMLElement): string | null {
  const slides = [...host.querySelectorAll('[aria-label^="banner-"]')]
  const active = slides.find((slide) => (slide.parentElement as HTMLElement).style.zIndex === '2')
  return active?.getAttribute('aria-label') ?? null
}

function mountAsyncCarousel() {
  const items = ref<ReturnType<typeof banners>>([])
  const host = document.createElement('div')
  document.body.appendChild(host)
  const wrapper = defineComponent({ render: () => h(HomeCarousel, { banners: items.value }) })
  const app = createApp(wrapper)
  app.mount(host)
  return {
    host,
    items,
    unmount: () => {
      app.unmount()
      host.remove()
    },
  }
}

describe('HomeCarousel', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('海报异步加载后自动轮播仍能启动', async () => {
    const { host, items, unmount } = mountAsyncCarousel()
    vi.advanceTimersByTime(20000)
    await nextTick()
    expect(visibleTitle(host)).toBeNull()

    items.value = banners(3)
    await nextTick()
    vi.advanceTimersByTime(5000)
    await nextTick()
    expect(visibleTitle(host)).toBe('banner-1')
    unmount()
  })

  it('鼠标悬停不再中断自动轮播', async () => {
    const { host, unmount } = mountCarousel(banners(3))
    const root = host.firstElementChild as HTMLElement

    root.dispatchEvent(new MouseEvent('mouseenter'))
    vi.advanceTimersByTime(5000)
    await nextTick()
    expect(visibleTitle(host)).toBe('banner-1')
    unmount()
  })

  it('不渲染左右箭头，只保留底部圆点', () => {
    const { host, unmount } = mountCarousel(banners(3))
    expect(host.querySelector('[aria-label="home.prevSlide"]')).toBeNull()
    expect(host.querySelector('[aria-label="home.nextSlide"]')).toBeNull()
    expect(host.querySelectorAll('[aria-label^="home.slideIndex"]')).toHaveLength(3)
    unmount()
  })

  it('底部圆点可切换，且切换后重新计时', async () => {
    const { host, unmount } = mountCarousel(banners(3))
    const dots = host.querySelectorAll('[aria-label^="home.slideIndex"]')

    vi.advanceTimersByTime(4000)
    ;(dots[2] as HTMLButtonElement).click()
    await nextTick()
    expect(visibleTitle(host)).toBe('banner-2')

    vi.advanceTimersByTime(4000)
    await nextTick()
    expect(visibleTitle(host)).toBe('banner-2')

    vi.advanceTimersByTime(1000)
    await nextTick()
    expect(visibleTitle(host)).toBe('banner-0')
    unmount()
  })

  it('当前海报优先，其解码完成后才低优先级预取相邻图', async () => {
    const items = banners(3).map((banner, index) => ({
      ...banner, image: `/api/v1/files/blobs/public/banner${index}`,
    }))
    const { host, unmount } = mountCarousel(items)
    try {
      const first = host.querySelector('img')!
      expect(host.querySelectorAll('img')).toHaveLength(1)
      expect(first.getAttribute('fetchpriority')).toBe('high')
      expect(first.getAttribute('srcset')).toContain('?w=640 640w')
      let finishDecode!: () => void
      Object.defineProperty(first, 'decode', { value: () => new Promise<void>(resolve => { finishDecode = resolve }) })
      first.dispatchEvent(new Event('load'))
      await nextTick()
      expect(host.querySelectorAll('img')).toHaveLength(1)
      finishDecode()
      await Promise.resolve()
      await nextTick()
      expect(host.querySelectorAll('img').length).toBeGreaterThanOrEqual(2)
      for (const image of host.querySelectorAll('img')) {
        expect(image.getAttribute('fetchpriority')).toBe('low')
      }
      expect(host.querySelectorAll('button[aria-current="true"]')).toHaveLength(1)
      expect(host.querySelector('button[aria-current="true"]')?.classList.contains('size-8')).toBe(true)
      expect(host.querySelector('button[aria-current="true"] span')?.classList.contains('size-1.5')).toBe(true)
    } finally { unmount() }
  })

  it('当前图失败仍可预取下一张并保留切换操作', async () => {
    const { host, unmount } = mountCarousel(banners(3))
    try {
      const first = host.querySelector('img')!
      first.dispatchEvent(new Event('error'))
      await nextTick()
      expect(host.querySelectorAll('img').length).toBeGreaterThanOrEqual(2)
      const dots = host.querySelectorAll<HTMLButtonElement>('button[aria-label^="home.slideIndex"]')
      dots[1]?.click()
      await nextTick()
      expect(visibleTitle(host)).toBe('banner-1')
    } finally { unmount() }
  })

  it('自动轮播会按间隔切换到下一张', async () => {
    const { host, unmount } = mountCarousel(banners(3))
    expect(visibleTitle(host)).toBe('banner-0')
    vi.advanceTimersByTime(5000)
    await nextTick()
    expect(visibleTitle(host)).toBe('banner-1')
    unmount()
  })
})
