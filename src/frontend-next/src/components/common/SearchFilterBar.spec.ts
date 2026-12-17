import { createApp, h } from 'vue'
import { expect, it, vi } from 'vitest'

import { i18n } from '@/i18n'
import SearchFilterBar from './SearchFilterBar.vue'

it('keeps a fill search field full-width below sm and flexible only from sm', () => {
  const host = document.createElement('div')
  const onSearch = vi.fn()
  const app = createApp({
    render: () =>
      h(
        SearchFilterBar,
        { fill: true, searchWidth: '280px', placeholder: 'Search', onSearch },
        { default: () => h('button', { type: 'button' }, '全部来源') },
      ),
  }).use(i18n)

  try {
    app.mount(host)
    const input = host.querySelector('input')!
    const field = input.parentElement!
    // jsdom does not implement flex layout; assert the breakpoint-scoped utilities.
    expect(Array.from(field.classList)).toEqual(
      expect.arrayContaining([
        'w-full',
        'shrink-0',
        'sm:grow',
        'sm:basis-[min(100%,var(--sf-search-w))]',
      ]),
    )
    expect(field.classList.contains('flex-1')).toBe(false)
    expect(field.style.getPropertyValue('--sf-search-w')).toBe('280px')
    input.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter' }))
    expect(onSearch).toHaveBeenCalledOnce()
  } finally {
    app.unmount()
  }
})
