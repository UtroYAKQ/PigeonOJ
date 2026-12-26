import { createApp, h, nextTick, reactive } from 'vue'
import { describe, expect, it, vi } from 'vitest'

import { i18n } from '@/i18n'
import ColumnLineList from './ColumnLineList.vue'
import OverflowText from './OverflowText.vue'
import type { AppTableColumn } from './table-types'

describe('ColumnLineList', () => {
  it('renders columns as borderless rows and forwards row clicks', async () => {
    const host = document.createElement('div')
    document.body.appendChild(host)
    const onRowClick = vi.fn()

    const app = createApp({
      render: () =>
        h(ColumnLineList, {
          columns: [{ key: 'name', title: 'Name' }],
          items: [{ name: 'Alpha' }],
          rowClick: onRowClick,
        }),
    })
    app.use(i18n)
    app.mount(host)

    expect(host.textContent).toContain('Name')
    expect(host.textContent).toContain('Alpha')

    const row = host.querySelector('[role="button"]')
    expect(row).not.toBeNull()
    row!.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    expect(onRowClick).toHaveBeenCalledWith({ name: 'Alpha' })

    const value = row!.querySelector<HTMLElement>('td')!
    value.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    expect(onRowClick).toHaveBeenCalledTimes(1)
    row!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    expect(onRowClick).toHaveBeenCalledTimes(2)

    app.unmount()
    host.remove()
  })
})

it('keeps space for flexible columns beside wide fixed columns', async () => {
  const props = reactive<{
    columns: AppTableColumn[]
    selectable?: boolean
    minWidth?: string
  }>({
    columns: [
      { key: 'title', title: 'Title' },
      { key: 'email', title: 'Email', width: '1fr' },
      { key: 'user', title: 'User', width: '240px' },
      { key: 'created_at', title: 'Created', width: '260px' },
      { key: 'status', title: 'Status', width: '150px' },
    ],
    selectable: true,
  })
  const host = document.createElement('div')
  const app = createApp({
    render: () => h(ColumnLineList, { ...props, items: [] }),
  }).use(i18n)
  const minWidth = () =>
    host.querySelector<HTMLElement>('[data-slot="table-container"]')?.style.minWidth

  try {
    app.mount(host)
    expect(minWidth()).toBe('1010px')

    props.minWidth = '1200px'
    await nextTick()
    expect(minWidth()).toBe('1200px')

    props.minWidth = undefined
    props.columns = [{ key: 'title', title: 'Title' }]
    await nextTick()
    expect(minWidth()).toBe('640px')

    props.columns = [{ key: 'title', title: 'Title', width: '40%' }]
    await nextTick()
    expect(minWidth()).toBe('640px')
  } finally {
    app.unmount()
  }
})

it('keeps locked history rows readable without a mouse or keyboard navigation target', () => {
  const host = document.createElement('div')
  const open = vi.fn()
  const app = createApp({
    render: () => h(ColumnLineList, {
      columns: [{ key: 'name', title: 'Name' }],
      items: [{ name: 'Locked', locked: true }, { name: 'Open', locked: false }],
      rowClick: open,
      rowDisabled: (row) => row.locked,
    }),
  }).use(i18n)
  app.mount(host)
  try {
    const [locked, available] = host.querySelectorAll('tbody tr')
    expect(locked?.textContent).toContain('Locked')
    expect(locked?.hasAttribute('tabindex')).toBe(false)
    expect(locked?.hasAttribute('role')).toBe(false)
    locked?.dispatchEvent(new MouseEvent('click'))
    locked?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }))
    expect(open).not.toHaveBeenCalled()
    available?.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }))
    expect(open).toHaveBeenCalledOnce()
  } finally {
    app.unmount()
  }
})

it('renders even explicitly clamped child text in full, without tooltips; header and cells default left', () => {
  const host = document.createElement('div')
  const long = '2026届软件开发二班 · 数据管理方向的周末训练营'
  const app = createApp({ render: () => h(ColumnLineList, {
    columns: [
      { key: 'name', title: 'Name' },
      { key: 'summary', title: 'Summary', cell: () => h(OverflowText, { text: long, lines: 2 }) },
    ],
    items: [{ name: long }],
  }) }).use(i18n)
  try {
    app.mount(host)
    for (const col of host.querySelectorAll('th,td')) expect(col.className).toContain('text-left')
    for (const cell of host.querySelectorAll('td')) {
      expect(cell.className).toContain('whitespace-normal')
      expect(cell.textContent).toBe(long)
      expect(cell.querySelector('.truncate,[data-slot="tooltip-trigger"]')).toBeNull()
    }
    expect(host.querySelector('td:nth-child(2) span')?.className).toContain('whitespace-normal')
  } finally { app.unmount() }
})

it('gives compact headers and cells matching gutters without taking space from long text', () => {
  const host = document.createElement('div')
  const app = createApp({
    render: () => h(ColumnLineList, {
      columns: [
        { key: 'title', title: 'Title', minWidth: 220 },
        { key: 'count', title: 'Problems', width: '84px' },
      ],
      items: [{ title: 'Wide title', count: 14 }],
    }),
  })
  app.use(i18n).mount(host)
  for (const selector of ['thead th', 'tbody td']) {
    const [title, count] = host.querySelectorAll(selector)
    expect(title?.classList.contains('px-3')).toBe(true)
    expect(count?.classList.contains('px-2')).toBe(true)
  }
  app.unmount()
})


it('uses one real new-tab link per openable problem row and keeps non-link actions', () => {
  const host = document.createElement('div')
  const fallback = vi.fn()
  const opened = vi.fn()
  const nestedAction = vi.fn()
  const app = createApp({ render: () => h(ColumnLineList, {
    columns: [
      { key: 'title', title: 'Title' },
      { key: 'status', title: 'Status' },
      { key: 'action', title: 'Action', cell: () => h('button', { onClick: nestedAction }, 'Action') },
    ],
    items: [
      { title: 'Available', status: 'Solved', href: '/problems/p1' },
      { title: 'Locked', status: 'Locked', href: '/problems/p2', disabled: true },
      { title: 'Draft', status: 'Draft' },
    ],
    rowHref: (row) => row.href,
    rowDisabled: (row) => row.disabled,
    rowClick: fallback,
  }) }).use(i18n)
  app.mount(host)
  try {
    const [available, locked, draft] = [...host.querySelectorAll<HTMLTableRowElement>('tbody tr')]
    const link = available!.querySelector<HTMLAnchorElement>('a')!
    link.addEventListener('click', (event) => { event.preventDefault(); opened(event) })
    expect(link.getAttribute('href')).toBe('/problems/p1')
    expect(link.target).toBe('_blank')
    expect(link.rel).toBe('noopener')
    expect(available!.getAttribute('role')).toBe('link')
    expect(available!.tabIndex).toBe(0)
    expect(locked!.querySelector('a')).toBeNull()
    expect(locked!.hasAttribute('tabindex')).toBe(false)
    link.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, ctrlKey: true }))
    expect(opened).toHaveBeenCalledTimes(1)
    expect(opened.mock.calls[0]![0].ctrlKey).toBe(true)
    available!.querySelector<HTMLElement>('td:nth-child(2)')!.click()
    available!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    available!.dispatchEvent(new KeyboardEvent('keydown', { key: ' ', bubbles: true }))
    expect(opened).toHaveBeenCalledTimes(4)
    available!.querySelector('button')!.click()
    expect(nestedAction).toHaveBeenCalledOnce()
    expect(opened).toHaveBeenCalledTimes(4)
    locked!.click()
    expect(fallback).not.toHaveBeenCalled()
    expect(draft!.querySelector('a')).toBeNull()
    draft!.click()
    expect(fallback).toHaveBeenCalledOnce()
  } finally { app.unmount() }
})
