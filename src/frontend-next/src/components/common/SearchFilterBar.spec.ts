import { createApp, h } from 'vue'
import { expect, it, vi } from 'vitest'

import { i18n } from '@/i18n'
import SearchFilterBar from './SearchFilterBar.vue'

it('keeps list search fields full-width on mobile and fixed-width on desktop', () => {
  const host = document.createElement('div')
  const onSearch = vi.fn()
  const app = createApp({
    render: () =>
      h(
        SearchFilterBar,
        { searchWidth: '280px', placeholder: 'Search', onSearch },
        { default: () => h('button', { type: 'button' }, '全部来源') },
      ),
  }).use(i18n)

  try {
    app.mount(host)
    const input = host.querySelector('input')!
    const field = input.parentElement!
    // jsdom does not implement flex layout; assert the breakpoint-scoped utilities.
    expect(Array.from(field.classList)).toEqual(
      expect.arrayContaining(['w-full', 'max-w-full', 'shrink-0', 'sm:w-[var(--sf-search-w)]']),
    )
    expect(field.classList.contains('sm:grow')).toBe(false)
    expect(field.classList.contains('flex-1')).toBe(false)
    expect(field.style.getPropertyValue('--sf-search-w')).toBe('280px')
    input.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter' }))
    expect(onSearch).toHaveBeenCalledOnce()
  } finally {
    app.unmount()
  }
})

it('keeps inline search and actions on one row without stretching on wide screens', () => {
  const host = document.createElement('div')
  const app = createApp({
    render: () =>
      h(
        SearchFilterBar,
        { inline: true, placeholder: 'Search' },
        { actions: () => h('button', { type: 'button' }, 'Refresh') },
      ),
  }).use(i18n)

  try {
    app.mount(host)
    const field = host.querySelector('input')!.parentElement!
    expect(Array.from(field.classList)).toEqual(
      expect.arrayContaining(['min-w-0', 'flex-1', 'sm:flex-initial', 'sm:w-[var(--sf-search-w)]']),
    )
    expect(field.style.getPropertyValue('--sf-search-w')).toBe('260px')
    expect(field.parentElement?.classList.contains('flex-wrap')).toBe(false)
    const spacer = Array.from(field.parentElement!.children).find(
      (el) => el.classList.contains('hidden') && el.classList.contains('sm:block'),
    )
    expect(spacer?.classList.contains('flex-1')).toBe(true)
  } finally {
    app.unmount()
  }
})
